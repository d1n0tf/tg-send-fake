# pyright: reportIncompatibleVariableOverride=false
from typing import Any, ClassVar, Generic, Iterable, List, Set, TypeVar

from tortoise.exceptions import MultipleObjectsReturned

from src.core.managers.base.cache import BaseCacheManager
from src.core.managers.base.cache_warm import iter_model_values, run_warm_query
from src.core.managers.base.repository import BaseRepository

T = TypeVar("T")


class BaseSetRepository(BaseRepository):
    model_cls: ClassVar[type]
    pk_field: ClassVar[str] = "uid"

    async def ensure_record(self, pk_value: Any):
        filter_dict = {self.pk_field: pk_value}
        try:
            return await self.model_cls.get_or_create(**filter_dict)
        except MultipleObjectsReturned:
            obj = await self.model_cls.filter(**filter_dict).first()
            if obj is None:
                raise
            return obj, False

    async def delete_record(self, pk_value: Any):
        await self.model_cls.filter(**{self.pk_field: pk_value}).delete()

    async def delete_multiple(self, pk_values: Iterable[Any]):
        pk_values = list(pk_values)
        if not pk_values:
            return
        chunk_size = 1000
        for i in range(0, len(pk_values), chunk_size):
            await self.model_cls.filter(
                **{f"{self.pk_field}__in": pk_values[i : i + chunk_size]}
            ).delete()

    async def get_existing(self, pk_values: Iterable[Any]) -> Set[Any]:
        pk_values = list(pk_values)
        if not pk_values:
            return set()
        existing = set()
        chunk_size = 1000
        for i in range(0, len(pk_values), chunk_size):
            rows = await run_warm_query(
                self.model_cls.filter(
                    **{f"{self.pk_field}__in": pk_values[i : i + chunk_size]}
                ).values_list(self.pk_field, flat=True)
            )
            existing.update(rows)
        return existing


class BaseSetCache(BaseCacheManager, Generic[T]):
    model_cls: ClassVar[type]
    pk_field: ClassVar[str] = "uid"

    def __init__(self, repo: BaseSetRepository, cache: Set[T]):
        super().__init__()
        self._cache: Set[T] = cache
        self._to_add: Set[T] = set()
        self._to_remove: Set[T] = set()
        self.repo = repo

    async def initialize(self):
        new_cache: Set[T] = set()
        async for rows in iter_model_values(
            self.model_cls,
            (self.pk_field,),
            label=self.__class__.__name__,
        ):
            new_cache.update(row[self.pk_field] for row in rows)

        async with self._lock:
            self._cache.clear()
            self._cache.update(new_cache)
            self._to_add.clear()
            self._to_remove.clear()
        await super().initialize()

    async def exists(self, key: T) -> bool:
        async with self._lock:
            return key in self._cache

    async def add(self, key: T) -> bool:
        async with self._lock:
            if key in self._cache:
                return False
            self._cache.add(key)
            if key in self._to_remove:
                self._to_remove.discard(key)
            else:
                self._to_add.add(key)
        return True

    async def remove(self, key: T) -> bool:
        async with self._lock:
            if key not in self._cache:
                return False
            self._cache.discard(key)
            if key in self._to_add:
                self._to_add.discard(key)
            else:
                self._to_remove.add(key)
        return True

    async def get_all(self) -> List[T]:
        async with self._lock:
            return list(self._cache)

    def build_model_instance(self, key: T):
        if self.pk_field is None:
            raise ValueError(
                f"{self.__class__.__name__} must override build_model_instance() "
                "when using a composite cache key"
            )
        return self.model_cls(**{self.pk_field: key})

    async def sync(self, batch_size: int = 1000):
        async with self._lock:
            to_add = set(self._to_add)
            to_remove = set(self._to_remove)

        if to_remove:
            keys = list(to_remove)
            for i in range(0, len(keys), batch_size):
                try:
                    await self.repo.delete_multiple(keys[i : i + batch_size])
                except Exception:
                    pass

        if to_add:
            keys = list(to_add)
            existing = await self.repo.get_existing(keys)
            to_create = [k for k in keys if k not in existing]
            items = [self.build_model_instance(k) for k in to_create]
            for i in range(0, len(items), batch_size):
                try:
                    if items[i : i + batch_size]:
                        await self.model_cls.bulk_create(
                            items[i : i + batch_size], batch_size=batch_size
                        )
                except Exception:
                    pass

        async with self._lock:
            self._to_add.difference_update(to_add)
            self._to_remove.difference_update(to_remove)
