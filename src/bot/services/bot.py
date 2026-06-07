from dataclasses import dataclass
from typing import Optional

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.enums import ParseMode
from aiogram.types import BotCommand

from src.bot import handlers
from src.bot.middlewares import loaded_middlewares
from src.core import config


@dataclass
class BotServiceConfig:
    token: str
    proxy: str | None = None


class BotService:
    def __init__(self, service_config: BotServiceConfig) -> None:
        self._config: BotServiceConfig = service_config
        self._bot: Optional[Bot] = None
        self._dp: Optional[Dispatcher] = None
        self._session: Optional[AiohttpSession] = None

    @property
    def bot(self) -> Bot:
        if self._bot is None:
            raise RuntimeError("Bot is not initialized. Call initialize() first.")
        return self._bot

    @property
    def dp(self) -> Dispatcher:
        if self._dp is None:
            raise RuntimeError(
                "Dispatcher is not initialized. Call initialize() first."
            )
        return self._dp

    async def initialize(self) -> None:
        if (
            hasattr(config.settings, "LOCAL_SESSION_URL")
            and config.settings.LOCAL_SESSION_URL  # type: ignore
        ):
            self._session = AiohttpSession(
                api=TelegramAPIServer.from_base(
                    config.settings.LOCAL_SESSION_URL,  # type: ignore
                    is_local=True,
                ),
                proxy=self._config.proxy,
            )
        if self._session is None:
            self._session = AiohttpSession(proxy=self._config.proxy)
        self._dp = Dispatcher()
        self._bot = Bot(
            token=self._config.token,
            session=self._session,
            default=DefaultBotProperties(
                parse_mode=ParseMode.HTML,
                link_preview_is_disabled=True,
            ),
        )

        for middleware_cls in loaded_middlewares:
            self.dp.update.middleware(middleware_cls())

        self._dp.include_router(handlers.root_router)
        await self._bot.set_my_commands(
            [
                BotCommand(command="start", description="Open Main Menu"),
                BotCommand(command="wallet", description="Open Wallet"),
                BotCommand(command="checks", description="Send Crypto via Checks"),
            ]
        )

    async def run(self) -> None:
        if self._bot is None or self._dp is None:
            await self.initialize()
        if self._bot is None or self._dp is None:
            raise RuntimeError("The bot or dispatcher failed to initialize.")

        await self._dp.start_polling(
            self._bot,
            allowed_updates=[
                "message",
                "callback_query",
                "inline_query",
                "chosen_inline_result",
            ],
        )

    async def close(self) -> None:
        if self._bot is not None:
            await self._bot.session.close()
