from loguru import logger

from src.core.config import database_config, settings
from src.core import logging

logging.setup_logger(level="INFO")


async def run():
    from tortoise import Tortoise

    await Tortoise.init(database_config)
    await Tortoise.generate_schemas()

    from src.core import managers, models

    await models.init()
    await managers.initialize()

    from src.bot.services.bot import BotService, BotServiceConfig
    botservice = BotService(
        service_config=BotServiceConfig(
            token=settings.TOKEN,
            proxy="http://DC4FVv:ZGChSa@196.16.8.131:9776",
        )
    )

    try:
        await botservice.run()
    finally:
        await botservice.close()
        await managers.close()
        await Tortoise.close_connections()

    logger.warning("Bot stopped")
