import asyncio
import os
from collections.abc import AsyncIterator, Iterable
from time import perf_counter
from typing import Any, Awaitable, TypeVar

from loguru import logger

T = TypeVar("T")


def _env_int(name: str, default: int, *, minimum: int = 1) -> int:
    try:
        value = int(os.getenv(name, ""))
    except (TypeError, ValueError):
        return default
    return max(value, minimum)


CACHE_WARM_BATCH_SIZE = _env_int("STARMANAGER_CACHE_WARM_BATCH_SIZE", 5000)
CACHE_WARM_QUERY_CONCURRENCY = _env_int(
    "STARMANAGER_CACHE_WARM_QUERY_CONCURRENCY", 1
)
MANAGER_INIT_CONCURRENCY = _env_int("STARMANAGER_MANAGER_INIT_CONCURRENCY", 4)
CACHE_INIT_CONCURRENCY = _env_int("STARMANAGER_CACHE_INIT_CONCURRENCY", 2)

_warm_query_limiters: dict[asyncio.AbstractEventLoop, asyncio.Semaphore] = {}


def _warm_query_limiter() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    limiter = _warm_query_limiters.get(loop)
    if limiter is None:
        limiter = asyncio.Semaphore(CACHE_WARM_QUERY_CONCURRENCY)
        _warm_query_limiters[loop] = limiter
    return limiter


async def run_warm_query(awaitable: Awaitable[T]) -> T:
    async with _warm_query_limiter():
        return await awaitable


async def gather_limited(
    awaitables: Iterable[Awaitable[T]],
    *,
    limit: int,
) -> list[T]:
    limiter = asyncio.Semaphore(limit)

    async def _run(awaitable: Awaitable[T]) -> T:
        async with limiter:
            return await awaitable

    return await asyncio.gather(*(_run(awaitable) for awaitable in awaitables))


def _model_pk_attr(model_cls: type) -> str:
    meta = getattr(model_cls, "_meta", None)
    pk_attr = getattr(meta, "pk_attr", None)
    if not pk_attr:
        raise ValueError(f"{model_cls.__name__} has no primary key field")
    return pk_attr


async def iter_model_values(
    model_cls: type,
    fields: Iterable[str],
    *,
    batch_size: int = CACHE_WARM_BATCH_SIZE,
    label: str | None = None,
    order_field: str | None = None,
) -> AsyncIterator[list[dict[str, Any]]]:
    order_field = order_field or _model_pk_attr(model_cls)
    select_fields = list(dict.fromkeys((*fields, order_field)))
    last_value: Any = None
    warm_label = label or model_cls.__name__
    started_at = perf_counter()
    batches = 0
    total_rows = 0
    completed = False

    try:
        while True:
            queryset = model_cls.all().order_by(order_field).limit(batch_size)
            if last_value is not None:
                queryset = queryset.filter(**{f"{order_field}__gt": last_value})

            rows = await run_warm_query(queryset.values(*select_fields))
            if not rows:
                completed = True
                break

            batches += 1
            total_rows += len(rows)
            yield rows

            last_value = rows[-1][order_field]
            if len(rows) < batch_size:
                completed = True
                break
    finally:
        duration = perf_counter() - started_at
        logger.debug(
            "Cache warm {} ({}) {} {} rows in {} batches, {:.3f}s, batch_size={}",
            warm_label,
            model_cls.__name__,
            "loaded" if completed else "interrupted after",
            total_rows,
            batches,
            duration,
            batch_size,
        )
