from typing import Any, ClassVar, Dict, Iterable, Optional, Tuple

from tortoise.exceptions import MultipleObjectsReturned

from src.core.managers.base.repository import BaseRepository


class TypicalRepositoryExtended(BaseRepository):
    """Extended repository with support for composite keys"""

    model_cls: ClassVar[type]
    pk_fields: ClassVar[tuple]  # tuple of field names

    async def ensure_record(
        self, pk_value: Any, defaults: Optional[Dict] = None
    ) -> Tuple[Any, bool]:
        if isinstance(pk_value, tuple):
            filter_dict = {
                self.pk_fields[i]: pk_value[i] for i in range(len(self.pk_fields))
            }
        else:
            filter_dict = {self.pk_fields[0]: pk_value}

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
        if isinstance(pk_value, tuple):
            filter_dict = {
                self.pk_fields[i]: pk_value[i] for i in range(len(self.pk_fields))
            }
        else:
            filter_dict = {self.pk_fields[0]: pk_value}
        return await self.model_cls.filter(**filter_dict).first()

    async def delete_record(self, pk_value: Any) -> None:
        if isinstance(pk_value, tuple):
            filter_dict = {
                self.pk_fields[i]: pk_value[i] for i in range(len(self.pk_fields))
            }
        else:
            filter_dict = {self.pk_fields[0]: pk_value}
        await self.model_cls.filter(**filter_dict).delete()

    async def delete_multiple(self, pk_values: Iterable[Any]) -> None:
        pk_values = list(pk_values)
        if not pk_values:
            return
        chunk_size = 1000
        for i in range(0, len(pk_values), chunk_size):
            chunk = pk_values[i : i + chunk_size]
            if isinstance(chunk[0], tuple):
                # For composite keys, delete by first field
                first_values = [v[0] for v in chunk]
                await self.model_cls.filter(
                    **{f"{self.pk_fields[0]}__in": first_values}
                ).delete()
            else:
                await self.model_cls.filter(
                    **{f"{self.pk_fields[0]}__in": chunk}
                ).delete()
