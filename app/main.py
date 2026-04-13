from __future__ import annotations

import asyncio
import logging

from app.config import get_settings
from app.db import Database
from app.platforms.tumblr import TumblrAdapter
from app.platforms.x import XAdapter
from app.services.publisher import PublisherService
from app.storage.files import FileStorage
from app.telegram.bot import TelegramApprovalBot

logger = logging.getLogger(__name__)


async def run() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    )
    settings = get_settings()
    logger.info(
        "Starting oneclick-post with source_channel_id=%s admin_user_id=%s x_enabled=%s tumblr_enabled=%s db=%s storage=%s",
        settings.telegram_source_channel_id,
        settings.telegram_admin_user_id,
        settings.x_enabled,
        settings.tumblr_enabled,
        settings.sqlite_path,
        settings.storage_dir,
    )
    db = Database(settings.sqlite_path)
    db.init()
    logger.info("Database initialized")

    storage = FileStorage(settings.storage_dir)
    publisher = PublisherService(
        db,
        x_adapter=XAdapter(settings),
        tumblr_adapter=TumblrAdapter(settings),
    )
    bot = TelegramApprovalBot(settings, db, publisher, storage)
    logger.info("Telegram bot initialized, starting polling")
    await bot.start()


if __name__ == "__main__":
    asyncio.run(run())
