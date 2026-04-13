from __future__ import annotations

import logging
from pathlib import Path

from aiogram import Bot

logger = logging.getLogger(__name__)


class FileStorage:
    def __init__(self, base_dir: Path) -> None:
        self.base_dir = base_dir

    async def download_telegram_file(
        self,
        bot: Bot,
        *,
        telegram_post_id: int,
        sort_order: int,
        file_id: str,
        file_unique_id: str,
    ) -> Path:
        post_dir = self.base_dir / str(telegram_post_id)
        post_dir.mkdir(parents=True, exist_ok=True)
        destination = post_dir / f"{sort_order:02d}-{file_unique_id}.jpg"
        logger.info(
            "Downloading Telegram file post_message_id=%s sort_order=%s destination=%s",
            telegram_post_id,
            sort_order,
            destination,
        )
        await bot.download(file_id, destination=destination)
        logger.info(
            "Downloaded Telegram file post_message_id=%s sort_order=%s destination=%s",
            telegram_post_id,
            sort_order,
            destination,
        )
        return destination
