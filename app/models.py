from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime


PlatformName = str


@dataclass(slots=True)
class MediaFile:
    id: int
    post_id: int
    telegram_file_id: str
    telegram_file_unique_id: str
    file_path: str
    sort_order: int
    mime_type: str


@dataclass(slots=True)
class Post:
    id: int
    telegram_chat_id: int
    telegram_message_id: int
    telegram_media_group_id: str | None
    caption_text: str
    content_type: str
    media_count: int
    status: str
    created_at: datetime


@dataclass(slots=True)
class PublishAttempt:
    id: int
    post_id: int
    platform: str
    status: str
    attempt_count: int
    last_error: str | None
    remote_ids_json: str | None
    published_at: datetime | None
    updated_at: datetime


@dataclass(slots=True)
class PostBundle:
    post: Post
    media_files: list[MediaFile]
    attempts: dict[str, PublishAttempt]
