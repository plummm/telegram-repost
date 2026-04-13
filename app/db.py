from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Iterator

from app.models import MediaFile, Post, PostBundle, PublishAttempt

logger = logging.getLogger(__name__)


def utcnow() -> str:
    return datetime.now(UTC).isoformat()


class Database:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        try:
            yield connection
            connection.commit()
        finally:
            connection.close()

    def init(self) -> None:
        logger.info("Initializing SQLite database at %s", self.db_path)
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS posts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    telegram_chat_id INTEGER NOT NULL,
                    telegram_message_id INTEGER NOT NULL,
                    telegram_media_group_id TEXT,
                    caption_text TEXT NOT NULL DEFAULT '',
                    content_type TEXT NOT NULL,
                    media_count INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    UNIQUE(telegram_chat_id, telegram_message_id)
                );

                CREATE TABLE IF NOT EXISTS media_files (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                    telegram_file_id TEXT NOT NULL,
                    telegram_file_unique_id TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    sort_order INTEGER NOT NULL,
                    mime_type TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS publish_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
                    platform TEXT NOT NULL,
                    status TEXT NOT NULL,
                    attempt_count INTEGER NOT NULL DEFAULT 0,
                    last_error TEXT,
                    remote_ids_json TEXT,
                    published_at TEXT,
                    updated_at TEXT NOT NULL,
                    UNIQUE(post_id, platform)
                );
                """
            )

    def get_post_by_source(
        self, telegram_chat_id: int, telegram_message_id: int
    ) -> Post | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM posts
                WHERE telegram_chat_id = ? AND telegram_message_id = ?
                """,
                (telegram_chat_id, telegram_message_id),
            ).fetchone()
        return self._row_to_post(row) if row else None

    def create_post(
        self,
        telegram_chat_id: int,
        telegram_message_id: int,
        telegram_media_group_id: str | None,
        caption_text: str,
        content_type: str,
        media_entries: list[dict[str, str | int]],
    ) -> PostBundle:
        with self.connect() as conn:
            existing = conn.execute(
                """
                SELECT * FROM posts
                WHERE telegram_chat_id = ? AND telegram_message_id = ?
                """,
                (telegram_chat_id, telegram_message_id),
            ).fetchone()
            if existing:
                post = self._row_to_post(existing)
                logger.info(
                    "Post already exists for chat_id=%s message_id=%s post_id=%s",
                    telegram_chat_id,
                    telegram_message_id,
                    post.id,
                )
                return self.get_post_bundle(post.id)

            created_at = utcnow()
            cursor = conn.execute(
                """
                INSERT INTO posts (
                    telegram_chat_id,
                    telegram_message_id,
                    telegram_media_group_id,
                    caption_text,
                    content_type,
                    media_count,
                    status,
                    created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
                """,
                (
                    telegram_chat_id,
                    telegram_message_id,
                    telegram_media_group_id,
                    caption_text,
                    content_type,
                    len(media_entries),
                    created_at,
                ),
            )
            post_id = int(cursor.lastrowid)
            logger.info(
                "Inserted post_id=%s from chat_id=%s message_id=%s media_count=%s",
                post_id,
                telegram_chat_id,
                telegram_message_id,
                len(media_entries),
            )
            conn.executemany(
                """
                INSERT INTO media_files (
                    post_id,
                    telegram_file_id,
                    telegram_file_unique_id,
                    file_path,
                    sort_order,
                    mime_type
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        post_id,
                        entry["telegram_file_id"],
                        entry["telegram_file_unique_id"],
                        entry["file_path"],
                        entry["sort_order"],
                        entry["mime_type"],
                    )
                    for entry in media_entries
                ],
            )
            for platform in ("x", "tumblr"):
                conn.execute(
                    """
                    INSERT INTO publish_attempts (
                        post_id,
                        platform,
                        status,
                        attempt_count,
                        updated_at
                    ) VALUES (?, ?, 'pending', 0, ?)
                    """,
                    (post_id, platform, created_at),
                )
            logger.info("Initialized publish attempts for post_id=%s", post_id)
        return self.get_post_bundle(post_id)

    def get_post_bundle(self, post_id: int) -> PostBundle:
        with self.connect() as conn:
            post_row = conn.execute(
                "SELECT * FROM posts WHERE id = ?",
                (post_id,),
            ).fetchone()
            media_rows = conn.execute(
                "SELECT * FROM media_files WHERE post_id = ? ORDER BY sort_order",
                (post_id,),
            ).fetchall()
            attempt_rows = conn.execute(
                "SELECT * FROM publish_attempts WHERE post_id = ?",
                (post_id,),
            ).fetchall()

        post = self._row_to_post(post_row)
        media_files = [self._row_to_media_file(row) for row in media_rows]
        attempts = {
            row["platform"]: self._row_to_publish_attempt(row) for row in attempt_rows
        }
        return PostBundle(post=post, media_files=media_files, attempts=attempts)

    def list_pending_posts(self) -> list[Post]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM posts
                WHERE status IN ('pending', 'partial', 'failed')
                ORDER BY id DESC
                """
            ).fetchall()
        return [self._row_to_post(row) for row in rows]

    def set_post_status(self, post_id: int, status: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE posts SET status = ? WHERE id = ?",
                (status, post_id),
            )

    def set_publish_attempt_result(
        self,
        post_id: int,
        platform: str,
        status: str,
        remote_ids: list[str] | None = None,
        error: str | None = None,
    ) -> None:
        now = utcnow()
        with self.connect() as conn:
            logger.info(
                "Updating publish attempt post_id=%s platform=%s status=%s remote_ids=%s error=%s",
                post_id,
                platform,
                status,
                remote_ids,
                error,
            )
            conn.execute(
                """
                UPDATE publish_attempts
                SET
                    status = ?,
                    attempt_count = attempt_count + 1,
                    last_error = ?,
                    remote_ids_json = ?,
                    published_at = CASE WHEN ? = 'success' THEN ? ELSE published_at END,
                    updated_at = ?
                WHERE post_id = ? AND platform = ?
                """,
                (
                    status,
                    error,
                    json.dumps(remote_ids) if remote_ids else None,
                    status,
                    now,
                    now,
                    post_id,
                    platform,
                ),
            )
            attempt_rows = conn.execute(
                "SELECT status FROM publish_attempts WHERE post_id = ?",
                (post_id,),
            ).fetchall()
            statuses = {row["status"] for row in attempt_rows}
            if statuses == {"success"}:
                post_status = "published"
            elif "success" in statuses and "failed" in statuses:
                post_status = "partial"
            elif statuses == {"failed"}:
                post_status = "failed"
            else:
                post_status = "pending"
            conn.execute(
                "UPDATE posts SET status = ? WHERE id = ?",
                (post_status, post_id),
            )
            logger.info(
                "Updated post_id=%s aggregate_status=%s platform_statuses=%s",
                post_id,
                post_status,
                sorted(statuses),
            )

    def mark_rejected(self, post_id: int) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE posts SET status = 'rejected' WHERE id = ?",
                (post_id,),
            )
            conn.execute(
                """
                UPDATE publish_attempts
                SET status = 'failed', last_error = 'Rejected by admin', updated_at = ?
                WHERE post_id = ? AND status = 'pending'
                """,
                (utcnow(), post_id),
            )
        logger.info("Marked post_id=%s as rejected", post_id)

    def _row_to_post(self, row: sqlite3.Row) -> Post:
        return Post(
            id=row["id"],
            telegram_chat_id=row["telegram_chat_id"],
            telegram_message_id=row["telegram_message_id"],
            telegram_media_group_id=row["telegram_media_group_id"],
            caption_text=row["caption_text"],
            content_type=row["content_type"],
            media_count=row["media_count"],
            status=row["status"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )

    def _row_to_media_file(self, row: sqlite3.Row) -> MediaFile:
        return MediaFile(
            id=row["id"],
            post_id=row["post_id"],
            telegram_file_id=row["telegram_file_id"],
            telegram_file_unique_id=row["telegram_file_unique_id"],
            file_path=row["file_path"],
            sort_order=row["sort_order"],
            mime_type=row["mime_type"],
        )

    def _row_to_publish_attempt(self, row: sqlite3.Row) -> PublishAttempt:
        return PublishAttempt(
            id=row["id"],
            post_id=row["post_id"],
            platform=row["platform"],
            status=row["status"],
            attempt_count=row["attempt_count"],
            last_error=row["last_error"],
            remote_ids_json=row["remote_ids_json"],
            published_at=datetime.fromisoformat(row["published_at"])
            if row["published_at"]
            else None,
            updated_at=datetime.fromisoformat(row["updated_at"]),
        )
