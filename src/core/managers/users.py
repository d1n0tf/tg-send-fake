from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, TypeAlias

from src.core.config import settings
from src.core.managers.base import (
    BaseCachedModel,
    BaseManager,
    TypicalCacheManager,
    TypicalRepository,
)
from src.core.models import User


@dataclass
class CachedUserRow(BaseCachedModel):
    tg_user_id: int


CacheKey: TypeAlias = int
Cache: TypeAlias = Dict[CacheKey, CachedUserRow]


class UserRepository(TypicalRepository):
    model_cls = User
    pk_field = "tg_user_id"


class UserCache(TypicalCacheManager[CachedUserRow]):
    model_cls = User
    cached_cls = CachedUserRow
    pk_field = "tg_user_id"

    async def ensure(self, tg_user_id: int) -> CachedUserRow:
        await self._ensure_cached(tg_user_id)
        row = await self.get(tg_user_id)
        if row is None:
            raise RuntimeError(f"User {tg_user_id} was not cached after ensure")
        return row

    async def exists(self, tg_user_id: int) -> bool:
        return await self.get(tg_user_id) is not None


class UserManager(BaseManager):
    def __init__(self):
        super().__init__()
        self._cache: Cache = {}
        self.repo: UserRepository = UserRepository()
        self.cache: UserCache = UserCache(self.repo, self._cache)

    async def initialize(self):
        await self.cache.initialize()

    async def ensure_user(self, tg_user_id: int) -> CachedUserRow:
        return await self.cache.ensure(tg_user_id)

    async def get_user(self, tg_user_id: int) -> CachedUserRow | None:
        return await self.cache.get(tg_user_id)

    async def get_model(self, tg_user_id: int) -> User | None:
        return await self.repo.get_record(tg_user_id)

    async def get(self, tg_user_id: int, field: str | None = None) -> Any:
        row = await self.get_user(tg_user_id)
        if row is None:
            return None
        return getattr(row, field, None) if field is not None else row

    async def exists(self, tg_user_id: int) -> bool:
        return await self.cache.exists(tg_user_id)

    async def delete(self, tg_user_id: int) -> bool:
        return await self.cache.delete(tg_user_id)

    async def get_all(self) -> list[CachedUserRow]:
        return await self.cache.get_all()

    async def is_owner(self, tg_user_id: int) -> bool:
        return tg_user_id in settings.OWNER_TELEGRAM_IDS

    async def is_admin(self, tg_user_id: int) -> bool:
        return tg_user_id in settings.ADMIN_TELEGRAM_IDS or await self.is_owner(
            tg_user_id
        )
