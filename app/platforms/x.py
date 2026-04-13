from __future__ import annotations

import asyncio
import logging
from pathlib import Path

import tweepy

from app.config import Settings
from app.platforms.base import PlatformAdapter, PublishPayload

logger = logging.getLogger(__name__)


class XAdapter(PlatformAdapter):
    platform_name = "x"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def publish(self, payload: PublishPayload) -> list[str]:
        if not self.settings.x_enabled:
            raise RuntimeError("X is not configured")

        def _publish() -> list[str]:
            logger.info(
                "Initializing X clients media_count=%s caption_length=%s",
                len(payload.media_paths),
                len(payload.caption),
            )
            auth = tweepy.OAuth1UserHandler(
                self.settings.x_api_key,
                self.settings.x_api_secret,
                self.settings.x_access_token,
                self.settings.x_access_token_secret,
            )
            media_api = tweepy.API(auth)
            client = tweepy.Client(
                consumer_key=self.settings.x_api_key,
                consumer_secret=self.settings.x_api_secret,
                access_token=self.settings.x_access_token,
                access_token_secret=self.settings.x_access_token_secret,
            )

            chunks = list(_chunk_media_paths(payload.media_paths, size=4))
            logger.info("Prepared %s X chunk(s) for publish", len(chunks))
            reply_to: int | None = None
            created_ids: list[str] = []
            total = len(chunks)
            for index, chunk in enumerate(chunks, start=1):
                logger.info(
                    "Uploading X chunk index=%s total=%s image_count=%s reply_to=%s",
                    index,
                    total,
                    len(chunk),
                    reply_to,
                )
                media_ids = [
                    str(media_api.media_upload(filename=str(path)).media_id_string)
                    for path in chunk
                ]
                logger.info(
                    "Uploaded X media chunk index=%s media_ids=%s",
                    index,
                    media_ids,
                )
                text = payload.caption
                if total > 1:
                    text = f"{payload.caption} [{index}/{total}]"
                logger.info(
                    "Creating X post chunk index=%s text_length=%s",
                    index,
                    len(text),
                )
                response = client.create_tweet(
                    text=text,
                    media_ids=media_ids,
                    in_reply_to_tweet_id=reply_to,
                )
                logger.info("Received X create_tweet response=%s", response)
                tweet_id = getattr(response.data, "get", None)
                if callable(tweet_id):
                    tweet_id = response.data.get("id")
                else:
                    tweet_id = response.data["id"]
                if tweet_id is None:
                    raise RuntimeError("X publish failed without a returned post ID")
                reply_to = int(tweet_id)
                created_ids.append(str(tweet_id))
                logger.info(
                    "Created X post chunk index=%s tweet_id=%s",
                    index,
                    tweet_id,
                )
            return created_ids

        return await asyncio.to_thread(_publish)


def _chunk_media_paths(paths: list[Path], size: int) -> list[list[Path]]:
    return [paths[index : index + size] for index in range(0, len(paths), size)]
