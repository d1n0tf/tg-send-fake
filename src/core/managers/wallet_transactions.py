from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from src.core.managers.base import BaseCachedModel, BaseManager, BaseRepository
from src.core.managers.currencies import normalize_currency_code
from src.core.models import Currency, User, Wallet, WalletTransaction


def _to_decimal(value: Decimal | int | float | str) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


@dataclass
class WalletTransactionRow(BaseCachedModel):
    id: int
    wallet_id: int
    currency_id: int
    amount: Decimal
    reason: str | None
    created_at: datetime


class WalletTransactionRepository(BaseRepository):
    async def create_record(
        self,
        wallet_id: int,
        currency_id: int,
        amount: Decimal | int | float | str,
        *,
        reason: str | None = None,
    ) -> WalletTransaction:
        return await WalletTransaction.create(
            wallet_id=wallet_id,
            currency_id=currency_id,
            amount=_to_decimal(amount),
            reason=reason,
        )

    async def get_record(self, transaction_id: int) -> WalletTransaction | None:
        return await WalletTransaction.filter(id=transaction_id).first()

    async def delete_record(self, transaction_id: int) -> None:
        await WalletTransaction.filter(id=transaction_id).delete()

    async def list_for_wallet(
        self,
        wallet_id: int,
        *,
        currency_id: int | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[WalletTransaction]:
        query = WalletTransaction.filter(wallet_id=wallet_id)
        if currency_id is not None:
            query = query.filter(currency_id=currency_id)
        return await query.order_by("-created_at").offset(offset).limit(limit)


class WalletTransactionManager(BaseManager):
    def __init__(self):
        repo = WalletTransactionRepository()
        super().__init__(repo=repo)
        self.repo: WalletTransactionRepository = repo

    async def create_transaction(
        self,
        wallet_id: int,
        currency_id: int,
        amount: Decimal | int | float | str,
        *,
        reason: str | None = None,
    ) -> WalletTransactionRow:
        row = await self.repo.create_record(
            wallet_id,
            currency_id,
            amount,
            reason=reason,
        )
        return WalletTransactionRow.from_model(row)

    async def create_for_user(
        self,
        tg_user_id: int,
        currency_code: str,
        amount: Decimal | int | float | str,
        *,
        reason: str | None = None,
        currency_name: str | None = None,
    ) -> WalletTransactionRow:
        user, _ = await User.get_or_create(tg_user_id=tg_user_id)
        wallet, _ = await Wallet.get_or_create(user_id=user.id)
        code = normalize_currency_code(currency_code)
        currency, _ = await Currency.get_or_create(
            code=code,
            defaults={"name": currency_name or code},
        )
        return await self.create_transaction(
            wallet.id,
            currency.id,
            amount,
            reason=reason,
        )

    async def get(self, transaction_id: int) -> WalletTransactionRow | None:
        row = await self.repo.get_record(transaction_id)
        return WalletTransactionRow.from_model(row) if row is not None else None

    async def list_for_wallet(
        self,
        wallet_id: int,
        *,
        currency_id: int | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[WalletTransactionRow]:
        rows = await self.repo.list_for_wallet(
            wallet_id,
            currency_id=currency_id,
            limit=limit,
            offset=offset,
        )
        return [WalletTransactionRow.from_model(row) for row in rows]

    async def list_for_user(
        self,
        tg_user_id: int,
        *,
        currency_code: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[WalletTransactionRow]:
        user = await User.filter(tg_user_id=tg_user_id).first()
        if user is None:
            return []
        wallet = await Wallet.filter(user_id=user.id).first()
        if wallet is None:
            return []

        currency_id = None
        if currency_code is not None:
            currency = await Currency.filter(
                code=normalize_currency_code(currency_code)
            ).first()
            if currency is None:
                return []
            currency_id = currency.id

        return await self.list_for_wallet(
            wallet.id,
            currency_id=currency_id,
            limit=limit,
            offset=offset,
        )

    async def delete(self, transaction_id: int) -> None:
        await self.repo.delete_record(transaction_id)
