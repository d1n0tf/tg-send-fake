import asyncio
from abc import ABC
from typing import Any, Dict, Iterable, List, Optional

from src.core.managers.base.cache import BaseCacheManager
from src.core.managers.base.cache_warm import CACHE_INIT_CONCURRENCY, gather_limited
from src.core.managers.base.repository import BaseRepository


async def initialize_caches(caches: Iterable[BaseCacheManager]):
    await gather_limited(
        (cache.initialize() for cache in caches),
        limit=CACHE_INIT_CONCURRENCY,
    )


class BaseManager(ABC):
    def __init__(
        self,
        repo: Optional[BaseRepository] = None,
        cache: Optional[BaseCacheManager] = None,
    ):
        self._lock = asyncio.Lock()
        self._cache: Dict[Any, Any] = {}
        self.repo = repo
        self.cache = cache

    async def _initialize_caches(self, caches: Iterable[BaseCacheManager]):
        await initialize_caches(caches)

    async def initialize(self):
        if self.cache is not None:
            await self.cache.initialize()

    async def close(self):
        if self.cache is not None:
            await self.cache.close()

    async def sync(self):
        if self.cache is not None:
            await self.cache.sync()


class BaseManagerGroup(ABC):
    def __init__(self):
        self.managers: List[BaseManager] = []

    async def initialize(self):
        await gather_limited(
            (m.initialize() for m in self.managers),
            limit=CACHE_INIT_CONCURRENCY,
        )

    async def close(self):
        for m in self.managers:
            if m.cache is not None:
                await m.cache.sync()
                await m.cache.close()

    async def sync(self):
        for m in self.managers:
            if m.cache is not None:
                await m.cache.sync()


class BaseEmptyManager(ABC): ...
