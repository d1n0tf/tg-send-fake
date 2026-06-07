from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields, is_dataclass
from functools import lru_cache
from typing import Any, ClassVar, Type, TypeVar

T = TypeVar("T", bound="BaseCachedModel")


@lru_cache(maxsize=None)
def _field_names(cls: type) -> tuple[str, ...]:
    return tuple(f.name for f in fields(cls))


def get_row_field(row: Any, name: str) -> Any:
    if isinstance(row, Mapping):
        return row[name]
    return getattr(row, name)


@dataclass
class BaseCachedModel:
    dict: ClassVar[Any] = asdict

    @classmethod
    def field_names(cls: type) -> tuple[str, ...]:
        if not is_dataclass(cls):
            raise TypeError(f"{cls.__name__} must be a dataclass")
        return _field_names(cls)

    @classmethod
    def from_model(cls: Type[T], model: Any) -> T:
        if not is_dataclass(cls):
            raise TypeError(f"{cls.__name__} must be a dataclass")
        init_kwargs = {}
        for name in cls.field_names():
            value = get_row_field(model, name)
            if isinstance(value, list):
                value = list(value)
            init_kwargs[name] = value
        return cls(**init_kwargs)
