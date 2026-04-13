from __future__ import annotations

import asyncio
import logging
from urllib.parse import urlparse

import pytumblr

from app.config import Settings
from app.platforms.base import PlatformAdapter, PublishPayload

logger = logging.getLogger(__name__)


class TumblrAdapter(PlatformAdapter):
    platform_name = "tumblr"

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    async def publish(self, payload: PublishPayload) -> list[str]:
        if not self.settings.tumblr_enabled:
            raise RuntimeError("Tumblr is not configured")

        def _publish() -> str:
            blog_identifier = _normalize_blog_identifier(
                self.settings.tumblr_blog_identifier
            )
            logger.info(
                "Initializing Tumblr client media_count=%s caption_length=%s configured_blog=%s normalized_blog=%s",
                len(payload.media_paths),
                len(payload.caption),
                self.settings.tumblr_blog_identifier,
                blog_identifier,
            )
            client = pytumblr.TumblrRestClient(
                self.settings.tumblr_consumer_key,
                self.settings.tumblr_consumer_secret,
                self.settings.tumblr_oauth_token,
                self.settings.tumblr_oauth_token_secret,
            )
            response = client.create_photo(
                blog_identifier,
                state="published",
                caption=payload.caption,
                data=[str(path) for path in payload.media_paths],
            )
            logger.info("Received Tumblr create_photo response=%s", response)
            if not isinstance(response, dict):
                raise RuntimeError("Tumblr returned an invalid response")
            post_id = None
            response_value = response.get("response")
            if isinstance(response_value, dict):
                post_id = response_value.get("id")
            if post_id is None:
                post_id = response.get("id")
            if not post_id:
                raise RuntimeError(_build_tumblr_error(response))
            logger.info("Created Tumblr post_id=%s", post_id)
            return str(post_id)

        return [await asyncio.to_thread(_publish)]


def _normalize_blog_identifier(raw_value: str | None) -> str:
    if not raw_value:
        raise RuntimeError("Tumblr blog identifier is missing")

    value = raw_value.strip().rstrip("/")
    if not value:
        raise RuntimeError("Tumblr blog identifier is empty")

    if "://" not in value and "/" in value:
        value = f"https://{value}"

    if "://" in value:
        parsed = urlparse(value)
        host = parsed.netloc.lower()
        path_parts = [part for part in parsed.path.split("/") if part]
        if host == "www.tumblr.com":
            if path_parts[:2] == ["blog", "view"] and len(path_parts) >= 3:
                return f"{path_parts[2]}.tumblr.com"
            if path_parts:
                return f"{path_parts[-1]}.tumblr.com"
            raise RuntimeError(
                "Tumblr blog identifier URL is missing the blog name in its path"
            )
        if host:
            return host

    if "/" in value:
        return f"{value.split('/')[-1]}.tumblr.com"
    if "." in value:
        return value.lower()
    return f"{value}.tumblr.com"


def _build_tumblr_error(response: dict) -> str:
    meta = response.get("meta")
    errors = response.get("errors")
    details: list[str] = []

    if isinstance(meta, dict):
        status = meta.get("status")
        msg = meta.get("msg")
        if status or msg:
            details.append(f"meta={status} {msg}".strip())

    if isinstance(errors, list) and errors:
        error_parts: list[str] = []
        for error in errors:
            if isinstance(error, dict):
                title = error.get("title")
                detail = error.get("detail")
                code = error.get("code")
                joined = " | ".join(
                    str(part) for part in [title, detail, code] if part is not None
                )
                if joined:
                    error_parts.append(joined)
        if error_parts:
            details.append("; ".join(error_parts))

    if not details:
        details.append(str(response))

    return f"Tumblr publish failed: {'; '.join(details)}"
