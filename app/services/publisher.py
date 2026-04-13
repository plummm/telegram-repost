from __future__ import annotations

import logging
from pathlib import Path

from app.db import Database
from app.models import PostBundle
from app.platforms.base import PublishPayload
from app.platforms.tumblr import TumblrAdapter
from app.platforms.x import XAdapter

logger = logging.getLogger(__name__)


class PublisherService:
    def __init__(
        self,
        db: Database,
        *,
        x_adapter: XAdapter,
        tumblr_adapter: TumblrAdapter,
    ) -> None:
        self.db = db
        self.adapters = {
            "x": x_adapter,
            "tumblr": tumblr_adapter,
        }

    async def publish(self, post_id: int, platforms: list[str]) -> PostBundle:
        bundle = self.db.get_post_bundle(post_id)
        media_paths = [Path(entry.file_path) for entry in bundle.media_files]
        payload = PublishPayload(caption=bundle.post.caption_text, media_paths=media_paths)
        logger.info(
            "Starting publish post_id=%s platforms=%s media_count=%s caption_length=%s",
            post_id,
            platforms,
            len(media_paths),
            len(payload.caption),
        )

        for platform in platforms:
            attempt = bundle.attempts[platform]
            if attempt.status == "success":
                logger.info(
                    "Skipping already-successful platform=%s for post_id=%s",
                    platform,
                    post_id,
                )
                continue

            adapter = self.adapters[platform]
            logger.info(
                "Publishing post_id=%s to platform=%s attempt_number=%s",
                post_id,
                platform,
                attempt.attempt_count + 1,
            )
            try:
                remote_ids = await adapter.publish(payload)
            except Exception as exc:
                logger.exception(
                    "Publish failed for post_id=%s platform=%s",
                    post_id,
                    platform,
                )
                self.db.set_publish_attempt_result(
                    post_id,
                    platform,
                    "failed",
                    error=str(exc),
                )
            else:
                logger.info(
                    "Publish succeeded for post_id=%s platform=%s remote_ids=%s",
                    post_id,
                    platform,
                    remote_ids,
                )
                self.db.set_publish_attempt_result(
                    post_id,
                    platform,
                    "success",
                    remote_ids=remote_ids,
                )

        updated_bundle = self.db.get_post_bundle(post_id)
        logger.info(
            "Finished publish post_id=%s final_status=%s",
            post_id,
            updated_bundle.post.status,
        )
        return updated_bundle

    async def retry_failed(self, post_id: int) -> PostBundle:
        bundle = self.db.get_post_bundle(post_id)
        failed_platforms = [
            platform
            for platform, attempt in bundle.attempts.items()
            if attempt.status == "failed"
        ]
        if not failed_platforms:
            logger.info("No failed platforms to retry for post_id=%s", post_id)
            return bundle
        logger.info(
            "Retrying failed platforms for post_id=%s platforms=%s",
            post_id,
            failed_platforms,
        )
        return await self.publish(post_id, failed_platforms)
