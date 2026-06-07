import asyncio
from copy import deepcopy
from dataclasses import MISSING
from dataclasses import fields as dc_fields
from typing import Any, ClassVar, Dict, Generic, List, Optional, Set, TypeVar

from loguru import logger

from src.core.managers.base.cache import BaseCacheManager
from src.core.managers.base.cache_warm import iter_model_values
from src.core.managers.base.cached_dataclass import get_row_field

CachedT = TypeVar("CachedT")


class TypicalCacheManager(BaseCacheManager, Generic[CachedT]):
    model_cls: ClassVar[type]
    cached_cls: ClassVar[type]
    pk_field: ClassVar[str]

    def __init__(
        self,
        repo: Any,
        cache: Dict,
        *,
        load_on_start: bool = True,
        background_load: bool = False,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._cache: Dict[Any, CachedT] = cache
        self._dirty: Set[Any] = set()
        self.repo = repo
        self._load_on_start = load_on_start
        self._background_load = background_load
        self._loaded = False
        self._load_task: Optional[asyncio.Task] = None
        if not hasattr(self, "_defaults"):
            self._defaults: Dict[str, Any] = {
                f.name: f.default
                for f in dc_fields(self.cached_cls)
                if f.default is not MISSING and f.name != self.pk_field
            }

    def _key_from_row(self, row: Any) -> Any:
        return get_row_field(row, self.pk_field)

    async def _fetch_cache_rows(self) -> Dict[Any, CachedT]:
        result: Dict[Any, CachedT] = {}
        async for rows in iter_model_values(
            self.model_cls,
            self.cached_cls.field_names(),
            label=self.__class__.__name__,
        ):
            result.update(
                {
                    self._key_from_row(row): self.cached_cls.from_model(row)
                    for row in rows
                }
            )
        return result

    async def _load_from_db(self, *, preserve_current: bool = False):
        new_cache = await self._fetch_cache_rows()
        async with self._lock:
            if preserve_current:
                new_cache.update(self._cache)
            self._cache.clear()
            self._cache.update(new_cache)
            self._loaded = True

    async def _background_load_from_db(self):
        try:
            await self._load_from_db(preserve_current=True)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception(
                "Background cache warm failed for {}",
                self.__class__.__name__,
            )

    def _start_background_load(self):
        if self._load_task is None or self._load_task.done():
            self._load_task = asyncio.create_task(
                self._background_load_from_db(),
                name=f"{self.__class__.__name__}-warm",
            )

    async def ensure_loaded(self):
        if self._loaded:
            return

        if self._load_task is None:
            self._start_background_load()

        if self._load_task is not None:
            await self._load_task

        if not self._loaded:
            await self._load_from_db(preserve_current=True)

    async def initialize(self):
        async with self._lock:
            self._cache.clear()
            self._dirty.clear()
            self._loaded = False

        if self._load_on_start:
            await self._load_from_db()
        elif self._background_load:
            self._start_background_load()
        else:
            async with self._lock:
                self._loaded = True

        await super().initialize()

    async def _ensure_cached(
        self, cache_key: Any, initial_data: Optional[Dict] = None
    ) -> bool:
        async with self._lock:
            if cache_key in self._cache:
                return False

        model, created = await self.repo.ensure_record(
            cache_key,
            defaults=self._defaults | (initial_data or {}),
        )
        async with self._lock:
            self._cache[cache_key] = self.cached_cls.from_model(model)
        return created

    async def get(self, cache_key: Any) -> Optional[CachedT]:
        await self.ensure_loaded()
        async with self._lock:
            row = self._cache.get(cache_key)
            return deepcopy(row) if row else None

    async def get_all(self, **filters) -> List[CachedT]:
        await self.ensure_loaded()
        async with self._lock:
            result = []
            for item in self._cache.values():
                if all(getattr(item, k, None) == v for k, v in filters.items()):
                    result.append(deepcopy(item))
        return result

    async def edit(self, cache_key: Any, *, ensure: bool = True, **fields) -> bool:
        if ensure:
            await self._ensure_cached(cache_key, fields)
        else:
            await self.ensure_loaded()
        async with self._lock:
            if not ensure and cache_key not in self._cache:
                return False
            row = self._cache[cache_key]
            for k, v in fields.items():
                setattr(row, k, v)
            self._dirty.add(cache_key)
        return True

    async def delete(self, cache_key: Any) -> bool:
        await self.ensure_loaded()
        async with self._lock:
            if cache_key not in self._cache:
                return False
            del self._cache[cache_key]
            self._dirty.discard(cache_key)
        try:
            await self.repo.delete_record(cache_key)
        except Exception:
            pass
        return True

    async def sync(self, batch_size: int = 1000):
        async with self._lock:
            if not self._dirty:
                return
            dirty = set(self._dirty)
            payloads = {k: deepcopy(self._cache[k]) for k in dirty if k in self._cache}

        if not payloads:
            return

        pk = self.pk_field
        model_cls = self.model_cls
        cached_cls = self.cached_cls
        field_names = [i for i in cached_cls.__dataclass_fields__ if i != 'dict']
        update_fields = [f for f in field_names if f != pk]

        items = list(payloads.items())
        for i in range(0, len(items), batch_size):
            batch = items[i : i + batch_size]
            pk_values = [k for k, _ in batch]

            existing = await model_cls.filter(**{f"{pk}__in": pk_values})
            existing_map = {getattr(r, pk): r for r in existing}

            to_update, to_create = [], []
            for key, cached in batch:
                if key in existing_map:
                    row = existing_map[key]
                    changed = False
                    for field in field_names:
                        val = getattr(cached, field)
                        if getattr(row, field) != val:
                            setattr(row, field, val)
                            changed = True
                    if changed:
                        to_update.append(row)
                else:
                    to_create.append(model_cls(**{**cached.__dict__, pk: key}))

            if to_update:
                await model_cls.bulk_update(
                    to_update, fields=update_fields, batch_size=batch_size
                )
            if to_create:
                await model_cls.bulk_create(to_create, batch_size=batch_size)

        async with self._lock:
            for ck, old_val in payloads.items():
                cur = self._cache.get(ck)
                if cur is None or cur.__dict__ == old_val.__dict__:
                    self._dirty.discard(ck)

    async def close(self):
        if self._load_task and not self._load_task.done():
            self._load_task.cancel()
            try:
                await self._load_task
            except asyncio.CancelledError:
                pass
        await super().close()
