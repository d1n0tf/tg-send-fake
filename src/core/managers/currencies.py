from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, TypeAlias

from src.core.managers.base import (
    BaseCachedModel,
    BaseManager,
    TypicalCacheManager,
    TypicalRepository,
)
from src.core.models import Currency


def normalize_currency_code(code: str) -> str:
    return code.strip().upper()


@dataclass
class CachedCurrencyRow(BaseCachedModel):
    code: str
    name: str
    decimals: int = 8
    symbol: str | None = None


CacheKey: TypeAlias = str
Cache: TypeAlias = Dict[CacheKey, CachedCurrencyRow]


class CurrencyRepository(TypicalRepository):
    model_cls = Currency
    pk_field = "code"

    async def ensure_record(self, pk_value: Any, defaults: Dict | None = None):
        return await super().ensure_record(
            normalize_currency_code(str(pk_value)),
            defaults=defaults,
        )

    async def get_record(self, pk_value: Any) -> Currency | None:
        return await super().get_record(normalize_currency_code(str(pk_value)))

    async def delete_record(self, pk_value: Any) -> None:
        await super().delete_record(normalize_currency_code(str(pk_value)))

    async def get_id(self, code: str) -> int | None:
        row = await self.get_record(code)
        return row.id if row is not None else None


class CurrencyCache(TypicalCacheManager[CachedCurrencyRow]):
    model_cls = Currency
    cached_cls = CachedCurrencyRow
    pk_field = "code"

    async def ensure(
        self,
        code: str,
        *,
        name: str | None = None,
        decimals: int = 8,
        symbol: str | None = None,
    ) -> CachedCurrencyRow:
        code = normalize_currency_code(code)
        await self._ensure_cached(
            code,
            {
                "name": name or code,
                "decimals": decimals,
                "symbol": symbol,
            },
        )
        row = await self.get(code)
        if row is None:
            raise RuntimeError(f"Currency {code} was not cached after ensure")
        return row


class CurrencyManager(BaseManager):
    def __init__(self):
        super().__init__()
        self._cache: Cache = {}
        self.repo: CurrencyRepository = CurrencyRepository()
        self.cache: CurrencyCache = CurrencyCache(self.repo, self._cache)

    async def initialize(self):
        await self.cache.initialize()

    async def ensure_currency(
        self,
        code: str,
        *,
        name: str | None = None,
        decimals: int = 8,
        symbol: str | None = None,
    ) -> CachedCurrencyRow:
        return await self.cache.ensure(
            code,
            name=name,
            decimals=decimals,
            symbol=symbol,
        )

    async def get_currency(self, code: str) -> CachedCurrencyRow | None:
        return await self.cache.get(normalize_currency_code(code))

    async def get_model(self, code: str) -> Currency | None:
        return await self.repo.get_record(code)

    async def get_id(self, code: str) -> int | None:
        return await self.repo.get_id(code)

    async def get(self, code: str, field: str | None = None) -> Any:
        row = await self.get_currency(code)
        if row is None:
            return None
        return getattr(row, field, None) if field is not None else row

    async def edit_currency(self, code: str, **fields: Any) -> bool:
        return await self.cache.edit(normalize_currency_code(code), **fields)

    async def delete(self, code: str) -> bool:
        return await self.cache.delete(normalize_currency_code(code))

    async def get_all(self) -> list[CachedCurrencyRow]:
        return await self.cache.get_all()
