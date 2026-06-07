from __future__ import annotations

from time import perf_counter

from loguru import logger

from src.core.managers.base.cache_warm import (
    MANAGER_INIT_CONCURRENCY,
    gather_limited,
)
from src.core.managers.checks import CheckManager
from src.core.managers.currencies import CurrencyManager
from src.core.managers.users import UserManager
from src.core.managers.wallet_balances import WalletBalanceManager
from src.core.managers.wallet_transactions import WalletTransactionManager
from src.core.managers.wallets import WalletManager


managers = [
    users := UserManager(),
    currencies := CurrencyManager(),
    wallets := WalletManager(),
    wallet_balances := WalletBalanceManager(),
    wallet_transactions := WalletTransactionManager(),
    checks := CheckManager(),
]

balances = wallet_balances
transactions = wallet_transactions


async def _initialize_manager(manager):
    started_at = perf_counter()
    await manager.initialize()
    logger.debug(
        "Manager {} initialized in {:.3f}s",
        manager.__class__.__name__,
        perf_counter() - started_at,
    )


async def initialize():
    started_at = perf_counter()
    await gather_limited(
        (_initialize_manager(manager) for manager in managers),
        limit=MANAGER_INIT_CONCURRENCY,
    )
    logger.info("Managers initialized in {:.3f}s", perf_counter() - started_at)


async def close():
    for manager in managers:
        await manager.sync()
        await manager.close()


__all__ = [
    "balances",
    "checks",
    "close",
    "currencies",
    "initialize",
    "managers",
    "transactions",
    "users",
    "wallet_balances",
    "wallet_transactions",
    "wallets",
]
