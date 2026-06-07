import asyncio

from loguru import logger


def main():
    from src import app

    logger.info("Starting unified app...")
    return asyncio.run(app.run())


if __name__ == "__main__":
    main()
