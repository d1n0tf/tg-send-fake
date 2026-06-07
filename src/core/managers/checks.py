from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from tortoise import timezone

from src.core.managers.base import BaseCachedModel, BaseManager, BaseRepository
from src.core.managers.currencies import normalize_currency_code
from src.core.models import (
    Check,
    CheckActivation,
    Currency,
    User,
    Wallet,
    WalletBalance,
    WalletTransaction,
)


def _to_decimal(value: Decimal | int | float | str) -> Decimal:
    return value if isinstance(value, Decimal) else Decimal(str(value))


@dataclass
class CheckRow(BaseCachedModel):
    token: str
    creator_id: int
    claimer_id: int | None
    currency_id: int
    amount: Decimal
    activations: int
    activations_left: int
    comment: str | None
    description: str | None
    pinned_tg_user_id: int | None
    image_file_id: str | None
    created_at: datetime
    claimed_at: datetime | None


@dataclass
class ClaimedCheck:
    check: Check
    claimant: User
    currency: Currency
    already_claimed: bool = False


class CheckRepository(BaseRepository):
    async def create_record(
        self,
        creator_tg_user_id: int,
        currency_code: str,
        amount: Decimal | int | float | str,
        *,
        activations: int = 1,
        comment: str | None = None,
        description: str | None = None,
        pinned_tg_user_id: int | None = None,
        image_file_id: str | None = None,
        currency_name: str | None = None,
    ) -> Check:
        creator, _ = await User.get_or_create(tg_user_id=creator_tg_user_id)
        code = normalize_currency_code(currency_code)
        currency, _ = await Currency.get_or_create(
            code=code,
            defaults={"name": currency_name or code},
        )

        for _ in range(5):
            token = secrets.token_urlsafe(12)
            exists = await Check.filter(token=token).exists()
            if not exists:
                break
        else:
            token = secrets.token_hex(16)

        return await Check.create(
            token=token,
            creator_id=creator.id,
            currency_id=currency.id,
            amount=_to_decimal(amount),
            activations=activations,
            activations_left=activations,
            comment=comment,
            description=description,
            pinned_tg_user_id=pinned_tg_user_id,
            image_file_id=image_file_id,
        )

    async def get_record(self, token: str) -> Check | None:
        return (
            await Check.filter(token=token)
            .select_related("creator", "claimer", "currency")
            .first()
        )

    async def delete_record(self, token: str) -> None:
        await Check.filter(token=token).delete()

    async def list_for_creator(self, creator_tg_user_id: int) -> list[Check]:
        creator = await User.filter(tg_user_id=creator_tg_user_id).first()
        if creator is None:
            return []
        return (
            await Check.filter(creator=creator)
            .select_related("creator", "claimer", "currency")
            .order_by("-created_at")
        )

    async def count_active_for_creator(self, creator_tg_user_id: int) -> int:
        creator = await User.filter(tg_user_id=creator_tg_user_id).first()
        if creator is None:
            return 0
        return await Check.filter(creator=creator, activations_left__gt=0).count()

    async def list_active_for_creator(
        self,
        creator_tg_user_id: int,
        *,
        offset: int = 0,
        limit: int = 10,
    ) -> list[Check]:
        creator = await User.filter(tg_user_id=creator_tg_user_id).first()
        if creator is None:
            return []
        return (
            await Check.filter(creator=creator, activations_left__gt=0)
            .select_related("creator", "claimer", "currency")
            .order_by("-created_at")
            .offset(max(0, offset))
            .limit(max(1, limit))
        )


class CheckManager(BaseManager):
    def __init__(self):
        repo = CheckRepository()
        super().__init__(repo=repo)
        self.repo: CheckRepository = repo

    async def create_check(
        self,
        creator_tg_user_id: int,
        currency_code: str,
        amount: Decimal | int | float | str,
        *,
        activations: int = 1,
        comment: str | None = None,
        description: str | None = None,
        pinned_tg_user_id: int | None = None,
        image_file_id: str | None = None,
        currency_name: str | None = None,
    ) -> Check:
        return await self.repo.create_record(
            creator_tg_user_id,
            currency_code,
            amount,
            activations=activations,
            comment=comment,
            description=description,
            pinned_tg_user_id=pinned_tg_user_id,
            image_file_id=image_file_id,
            currency_name=currency_name,
        )

    async def get(self, token: str) -> Check | None:
        return await self.repo.get_record(token)

    async def list_for_creator(self, creator_tg_user_id: int) -> list[Check]:
        return await self.repo.list_for_creator(creator_tg_user_id)

    async def count_active_for_creator(self, creator_tg_user_id: int) -> int:
        return await self.repo.count_active_for_creator(creator_tg_user_id)

    async def list_active_for_creator(
        self,
        creator_tg_user_id: int,
        *,
        offset: int = 0,
        limit: int = 10,
    ) -> list[Check]:
        return await self.repo.list_active_for_creator(
            creator_tg_user_id,
            offset=offset,
            limit=limit,
        )

    async def claim(self, token: str, claimant_tg_user_id: int) -> ClaimedCheck | None:
        async with self._lock:
            check = await self.repo.get_record(token)
            if check is None:
                return None
            claimant, _ = await User.get_or_create(tg_user_id=claimant_tg_user_id)

            existing_activation = await CheckActivation.filter(
                check=check,
                user=claimant,
            ).first()
            if existing_activation is not None:
                return ClaimedCheck(
                    check=check,
                    claimant=claimant,
                    currency=check.currency,
                    already_claimed=True,
                )
            if check.activations_left <= 0:
                return ClaimedCheck(
                    check=check,
                    claimant=claimant,
                    currency=check.currency,
                    already_claimed=True,
                )
            if check.creator.tg_user_id == claimant_tg_user_id:
                raise ValueError("SELF_CLAIM")
            if (
                check.pinned_tg_user_id is not None
                and check.pinned_tg_user_id != claimant_tg_user_id
            ):
                raise ValueError("PINNED_USER")

            creator_wallet, _ = await Wallet.get_or_create(user_id=check.creator.id)
            claimant_wallet, _ = await Wallet.get_or_create(user_id=claimant.id)

            creator_balance, _ = await WalletBalance.get_or_create(
                wallet_id=creator_wallet.id,
                currency_id=check.currency.id,
                defaults={"amount": Decimal("0")},
            )
            claimant_balance, _ = await WalletBalance.get_or_create(
                wallet_id=claimant_wallet.id,
                currency_id=check.currency.id,
                defaults={"amount": Decimal("0")},
            )

            if creator_balance.amount < check.amount:
                raise ValueError("INSUFFICIENT_FUNDS")

            creator_balance.amount -= check.amount
            claimant_balance.amount += check.amount
            await creator_balance.save(update_fields=["amount"])
            await claimant_balance.save(update_fields=["amount"])

            await WalletTransaction.create(
                wallet_id=creator_wallet.id,
                currency_id=check.currency.id,
                amount=-check.amount,
                reason=f"check:{check.token}",
            )
            await WalletTransaction.create(
                wallet_id=claimant_wallet.id,
                currency_id=check.currency.id,
                amount=check.amount,
                reason=f"check:{check.token}",
            )

            await CheckActivation.create(check=check, user=claimant)

            claimed_at = timezone.now()
            activations_left = max(0, check.activations_left - 1)
            await Check.filter(id=check.id).update(
                claimer_id=claimant.id if check.claimer is None else check.claimer.id,
                activations_left=activations_left,
                claimed_at=claimed_at if activations_left == 0 else check.claimed_at,
            )

            check.claimer = claimant
            check.activations_left = activations_left
            if activations_left == 0:
                check.claimed_at = claimed_at
            return ClaimedCheck(check=check, claimant=claimant, currency=check.currency)

    async def update_description(self, token: str, description: str | None) -> bool:
        updated = await Check.filter(token=token).update(description=description)
        return bool(updated)

    async def pin_to_user(self, token: str, tg_user_id: int | None) -> bool:
        updated = await Check.filter(token=token).update(pinned_tg_user_id=tg_user_id)
        return bool(updated)

    async def set_image(self, token: str, file_id: str | None) -> bool:
        updated = await Check.filter(token=token).update(image_file_id=file_id)
        return bool(updated)

    async def delete(self, token: str) -> None:
        await self.repo.delete_record(token)
