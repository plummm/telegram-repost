from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable

from aiogram.types import Message

logger = logging.getLogger(__name__)


AlbumCallback = Callable[[list[Message]], Awaitable[None]]


class AlbumBuffer:
    def __init__(self, delay_seconds: float, on_album_ready: AlbumCallback) -> None:
        self.delay_seconds = delay_seconds
        self.on_album_ready = on_album_ready
        self._messages: dict[str, list[Message]] = {}
        self._tasks: dict[str, asyncio.Task[None]] = {}

    async def add(self, message: Message) -> None:
        media_group_id = message.media_group_id
        if media_group_id is None:
            logger.info(
                "Immediate flush for single photo message_id=%s",
                message.message_id,
            )
            await self.on_album_ready([message])
            return

        self._messages.setdefault(media_group_id, []).append(message)
        logger.info(
            "Buffered album message media_group_id=%s message_id=%s buffered_count=%s",
            media_group_id,
            message.message_id,
            len(self._messages[media_group_id]),
        )
        task = self._tasks.get(media_group_id)
        if task:
            task.cancel()
            logger.info("Reset album timer for media_group_id=%s", media_group_id)
        self._tasks[media_group_id] = asyncio.create_task(
            self._flush_after_delay(media_group_id)
        )

    async def _flush_after_delay(self, media_group_id: str) -> None:
        try:
            await asyncio.sleep(self.delay_seconds)
            messages = sorted(
                self._messages.pop(media_group_id, []),
                key=lambda message: message.message_id,
            )
            if messages:
                logger.info(
                    "Flushing album media_group_id=%s message_count=%s",
                    media_group_id,
                    len(messages),
                )
                await self.on_album_ready(messages)
        except Exception:
            logger.exception("Album flush failed for media_group_id=%s", media_group_id)
        finally:
            self._tasks.pop(media_group_id, None)
