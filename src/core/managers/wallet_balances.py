from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from src.core.managers.base import BaseCachedModel, BaseManager, BaseRepository
from src.core.managers.currencies import normalize_currency_code
from src.core.managers.wallet_transactions import WalletTransactionRow
from src.core.models import Currency, User, Wallet, WalletBalance, WalletTransaction


def _to_decimal(value: Decimal | int | float | str) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


@dataclass
class WalletBalanceRow(BaseCachedModel):
    wallet_id: int
    currency_id: int
    amount: Decimal = Decimal("0")


class WalletBalanceRepository(BaseRepository):
    async def ensure_record(
        self,
        wallet_id: int,
        currency_id: int,
        *,
        amount: Decimal | int | float | str = Decimal("0"),
    ) -> tuple[WalletBalance, bool]:
        return await WalletBalance.get_or_create(
            wallet_id=wallet_id,
            currency_id=currency_id,
            defaults={"amount": _to_decimal(amount)},
        )

    async def get_record(
        self,
        wallet_id: int,
        currency_id: int,
    ) -> WalletBalance | None:
        return await WalletBalance.filter(
            wallet_id=wallet_id,
            currency_id=currency_id,
        ).first()

    async def list_for_wallet(self, wallet_id: int) -> list[WalletBalance]:
        return await WalletBalance.filter(wallet_id=wallet_id)

    async def delete_record(self, wallet_id: int, currency_id: int) -> None:
        await WalletBalance.filter(
            wallet_id=wallet_id,
            currency_id=currency_id,
        ).delete()


class WalletBalanceManager(BaseManager):
    def __init__(self):
        repo = WalletBalanceRepository()
        super().__init__(repo=repo)
        self.repo: WalletBalanceRepository = repo

    async def ensure_balance(
        self,
        wallet_id: int,
        currency_id: int,
        *,
        amount: Decimal | int | float | str = Decimal("0"),
    ) -> WalletBalanceRow:
        row, _ = await self.repo.ensure_record(
            wallet_id,
            currency_id,
            amount=amount,
        )
        return WalletBalanceRow.from_model(row)

    async def get_balance_row(
        self,
        wallet_id: int,
        currency_id: int,
    ) -> WalletBalanceRow | None:
        row = await self.repo.get_record(wallet_id, currency_id)
        return WalletBalanceRow.from_model(row) if row is not None else None

    async def get_balance(self, wallet_id: int, currency_id: int) -> Decimal:
        row = await self.get_balance_row(wallet_id, currency_id)
        return row.amount if row is not None else Decimal("0")

    async def set_amount(
        self,
        wallet_id: int,
        currency_id: int,
        amount: Decimal | int | float | str,
    ) -> WalletBalanceRow:
        amount = _to_decimal(amount)
        async with self._lock:
            row, _ = await self.repo.ensure_record(wallet_id, currency_id)
            row.amount = amount
            await row.save(update_fields=["amount"])
        return WalletBalanceRow.from_model(row)

    async def add_amount(
        self,
        wallet_id: int,
        currency_id: int,
        amount: Decimal | int | float | str,
        *,
        allow_negative: bool = True,
    ) -> WalletBalanceRow:
        delta = _to_decimal(amount)
        async with self._lock:
            row, _ = await self.repo.ensure_record(wallet_id, currency_id)
            new_amount = row.amount + delta
            if not allow_negative and new_amount < 0:
                raise ValueError("Insufficient wallet balance")
            row.amount = new_amount
            await row.save(update_fields=["amount"])
        return WalletBalanceRow.from_model(row)

    async def apply_user_amount(
        self,
        tg_user_id: int,
        currency_code: str,
        amount: Decimal | int | float | str,
        *,
        reason: str | None = None,
        allow_negative: bool = True,
        currency_name: str | None = None,
        record_transaction: bool = True,
    ) -> tuple[WalletBalanceRow, WalletTransactionRow | None]:
        delta = _to_decimal(amount)
        code = normalize_currency_code(currency_code)
        async with self._lock:
            user, _ = await User.get_or_create(tg_user_id=tg_user_id)
            wallet, _ = await Wallet.get_or_create(user_id=user.id)
            currency, _ = await Currency.get_or_create(
                code=code,
                defaults={"name": currency_name or code},
            )
            balance, _ = await self.repo.ensure_record(wallet.id, currency.id)
            new_amount = balance.amount + delta
            if not allow_negative and new_amount < 0:
                raise ValueError("Insufficient wallet balance")
            balance.amount = new_amount
            await balance.save(update_fields=["amount"])

            transaction_row = None
            if record_transaction:
                transaction = await WalletTransaction.create(
                    wallet_id=wallet.id,
                    currency_id=currency.id,
                    amount=delta,
                    reason=reason,
                )
                transaction_row = WalletTransactionRow.from_model(transaction)

        return WalletBalanceRow.from_model(balance), transaction_row

    async def get_user_balance(
        self,
        tg_user_id: int,
        currency_code: str,
    ) -> Decimal:
        user = await User.filter(tg_user_id=tg_user_id).first()
        if user is None:
            return Decimal("0")
        wallet = await Wallet.filter(user_id=user.id).first()
        if wallet is None:
            return Decimal("0")
        currency = await Currency.filter(
            code=normalize_currency_code(currency_code)
        ).first()
        if currency is None:
            return Decimal("0")
        return await self.get_balance(wallet.id, currency.id)

    async def list_for_wallet(self, wallet_id: int) -> list[WalletBalanceRow]:
        rows = await self.repo.list_for_wallet(wallet_id)
        return [WalletBalanceRow.from_model(row) for row in rows]

    async def list_for_user(self, tg_user_id: int) -> list[WalletBalanceRow]:
        user = await User.filter(tg_user_id=tg_user_id).first()
        if user is None:
            return []
        wallet = await Wallet.filter(user_id=user.id).first()
        if wallet is None:
            return []
        return await self.list_for_wallet(wallet.id)

    async def delete(self, wallet_id: int, currency_id: int) -> None:
        await self.repo.delete_record(wallet_id, currency_id)
