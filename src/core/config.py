from typing import List

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class LogsSettings(BaseSettings):
    chat_id: int = 0
    chat_activate_thread_id: int = 0
    access_levels_thread_id: int = 0
    punishments_thread_id: int = 0
    invites_thread_id: int = 0
    general_thread_id: int = 0


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_nested_delimiter="__", extra="allow"
    )

    logs: LogsSettings = Field(default_factory=LogsSettings)

    TOKEN: str
    DATABASE_URL: str = "sqlite://db.sqlite3"
    PUBLIC_BASE_URL: str | None = None
    WEB_HOST: str = "0.0.0.0"
    WEB_PORT: int = 8080

    OWNER_TELEGRAM_IDS: List[int] = Field(default_factory=list)
    ADMIN_TELEGRAM_IDS: List[int] = Field(default_factory=list)


settings = Settings()  # type: ignore

database_config = {
    "connections": {"default": settings.DATABASE_URL},
    "apps": {
        "models": {
            "models": ["src.core.models", "aerich.models"],
            "default_connection": "default",
        },
    },
}
