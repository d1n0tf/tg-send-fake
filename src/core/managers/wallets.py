from __future__ import annotations

from typing import Iterable

from src.core.managers.base import BaseManager, BaseRepository
from src.core.models import User, Wallet


class WalletRepository(BaseRepository):
    async def ensure_for_tg_user_id(self, tg_user_id: int) -> tuple[Wallet, bool]:
        user, _ = await User.get_or_create(tg_user_id=tg_user_id)
        return await self.ensure_for_user_id(user.id)

    async def ensure_for_user_id(self, user_id: int) -> tuple[Wallet, bool]:
        return await Wallet.get_or_create(user_id=user_id)

    async def get_for_tg_user_id(self, tg_user_id: int) -> Wallet | None:
        user = await User.filter(tg_user_id=tg_user_id).first()
        if user is None:
            return None
        return await Wallet.filter(user_id=user.id).first()

    async def get_for_user_id(self, user_id: int) -> Wallet | None:
        return await Wallet.filter(user_id=user_id).first()

    async def get_record(self, wallet_id: int) -> Wallet | None:
        return await Wallet.filter(id=wallet_id).first()

    async def delete_record(self, wallet_id: int) -> None:
        await Wallet.filter(id=wallet_id).delete()

    async def list_records(self, wallet_ids: Iterable[int] | None = None) -> list[Wallet]:
        query = Wallet.all()
        if wallet_ids is not None:
            wallet_ids = list(wallet_ids)
            if not wallet_ids:
                return []
            query = query.filter(id__in=wallet_ids)
        return await query


class WalletManager(BaseManager):
    def __init__(self):
        repo = WalletRepository()
        super().__init__(repo=repo)
        self.repo: WalletRepository = repo

    async def ensure_wallet(self, tg_user_id: int) -> Wallet:
        wallet, _ = await self.repo.ensure_for_tg_user_id(tg_user_id)
        return wallet

    async def ensure_for_user_id(self, user_id: int) -> Wallet:
        wallet, _ = await self.repo.ensure_for_user_id(user_id)
        return wallet

    async def get_wallet(self, tg_user_id: int) -> Wallet | None:
        return await self.repo.get_for_tg_user_id(tg_user_id)

    async def get_by_user_id(self, user_id: int) -> Wallet | None:
        return await self.repo.get_for_user_id(user_id)

    async def get_by_id(self, wallet_id: int) -> Wallet | None:
        return await self.repo.get_record(wallet_id)

    async def get_wallet_id(self, tg_user_id: int) -> int | None:
        wallet = await self.get_wallet(tg_user_id)
        return wallet.id if wallet is not None else None

    async def delete(self, wallet_id: int) -> None:
        await self.repo.delete_record(wallet_id)

    async def list_wallets(
        self,
        wallet_ids: Iterable[int] | None = None,
    ) -> list[Wallet]:
        return await self.repo.list_records(wallet_ids)
