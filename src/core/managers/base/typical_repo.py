from typing import Any, ClassVar, Dict, Iterable, Optional, Tuple

from tortoise.exceptions import MultipleObjectsReturned

from src.core.managers.base.repository import BaseRepository


class TypicalRepository(BaseRepository):
    model_cls: ClassVar[type]
    pk_field: ClassVar[str]

    async def ensure_record(
        self, pk_value: Any, defaults: Optional[Dict] = None
    ) -> Tuple[Any, bool]:
        filter_dict = {self.pk_field: pk_value}
        try:
            obj, created = await self.model_cls.get_or_create(
                **filter_dict, defaults=defaults or {}
            )
            return obj, created
        except MultipleObjectsReturned:
            obj = await self.model_cls.filter(**filter_dict).first()
            if obj is None:
                raise
            return obj, False

    async def get_record(self, pk_value: Any) -> Optional[Any]:
        return await self.model_cls.filter(**{self.pk_field: pk_value}).first()

    async def delete_record(self, pk_value: Any) -> None:
        await self.model_cls.filter(**{self.pk_field: pk_value}).delete()

    async def delete_multiple(self, pk_values: Iterable[Any]) -> None:
        pk_values = list(pk_values)
        if not pk_values:
            return
        chunk_size = 1000
        for i in range(0, len(pk_values), chunk_size):
            await self.model_cls.filter(
                **{f"{self.pk_field}__in": pk_values[i : i + chunk_size]}
            ).delete()
