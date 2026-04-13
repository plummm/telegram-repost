from __future__ import annotations

import logging

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from app.config import Settings
from app.db import Database
from app.services.publisher import PublisherService
from app.storage.files import FileStorage
from app.telegram.album_buffer import AlbumBuffer
from app.telegram.formatter import build_preview_text, build_status_text

logger = logging.getLogger(__name__)


class TelegramApprovalBot:
    def __init__(
        self,
        settings: Settings,
        db: Database,
        publisher: PublisherService,
        storage: FileStorage,
    ) -> None:
        self.settings = settings
        self.db = db
        self.publisher = publisher
        self.storage = storage
        self.bot = Bot(token=settings.telegram_bot_token)
        self.dispatcher = Dispatcher()
        self.router = Router()
        self.album_buffer = AlbumBuffer(
            settings.album_collection_window_seconds,
            self._ingest_messages,
        )
        self._register_routes()
        self.dispatcher.include_router(self.router)

    def _register_routes(self) -> None:
        self.router.message.register(self.handle_start, Command("start"))
        self.router.message.register(self.handle_pending, Command("pending"))
        self.router.message.register(self.handle_status, Command("status"))
        self.router.message.register(self.handle_debug, Command("debug"))
        self.router.channel_post.register(self.handle_channel_post)
        self.router.callback_query.register(self.handle_callback, F.data.startswith("post:"))

    async def start(self) -> None:
        logger.info("Starting Telegram polling loop")
        await self.dispatcher.start_polling(self.bot)

    async def handle_start(self, message: Message) -> None:
        if not self._is_admin_message(message):
            logger.warning(
                "Ignoring /start from unauthorized chat=%s user=%s",
                message.chat.id,
                getattr(message.from_user, "id", None),
            )
            return
        logger.info("Received /start from admin user=%s", message.from_user.id)
        await message.answer("Bot is ready. Use /pending to review unpublished posts.")

    async def handle_pending(self, message: Message) -> None:
        if not self._is_admin_message(message):
            logger.warning(
                "Ignoring /pending from unauthorized chat=%s user=%s",
                message.chat.id,
                getattr(message.from_user, "id", None),
            )
            return
        logger.info("Received /pending from admin user=%s", message.from_user.id)
        posts = self.db.list_pending_posts()
        if not posts:
            logger.info("No pending posts found")
            await message.answer("No pending or failed posts.")
            return
        logger.info("Sending %s pending posts to admin", len(posts))
        for post in posts:
            bundle = self.db.get_post_bundle(post.id)
            await message.answer(
                build_status_text(bundle),
                reply_markup=self._build_keyboard(bundle),
            )

    async def handle_status(self, message: Message, command: CommandObject) -> None:
        if not self._is_admin_message(message):
            logger.warning(
                "Ignoring /status from unauthorized chat=%s user=%s",
                message.chat.id,
                getattr(message.from_user, "id", None),
            )
            return
        if not command.args or not command.args.isdigit():
            await message.answer("Usage: /status <post_id>")
            return
        post_id = int(command.args)
        logger.info("Received /status for post_id=%s", post_id)
        bundle = self.db.get_post_bundle(post_id)
        await message.answer(
            build_status_text(bundle),
            reply_markup=self._build_keyboard(bundle),
        )

    async def handle_debug(self, message: Message) -> None:
        if not self._is_admin_message(message):
            logger.warning(
                "Ignoring /debug from unauthorized chat=%s user=%s",
                message.chat.id,
                getattr(message.from_user, "id", None),
            )
            return
        logger.info("Received /debug from admin user=%s", message.from_user.id)
        await message.answer(
            "\n".join(
                [
                    f"Configured source channel ID: {self.settings.telegram_source_channel_id}",
                    f"Configured admin user ID: {self.settings.telegram_admin_user_id}",
                    f"X enabled: {self.settings.x_enabled}",
                    f"Tumblr enabled: {self.settings.tumblr_enabled}",
                ]
            )
        )

    async def handle_channel_post(self, message: Message) -> None:
        logger.info(
            "Received channel post chat_id=%s message_id=%s media_group_id=%s has_photo=%s caption_present=%s",
            message.chat.id,
            message.message_id,
            message.media_group_id,
            bool(message.photo),
            bool(message.caption),
        )
        if message.chat.id != self.settings.telegram_source_channel_id:
            logger.warning(
                "Ignoring channel post from unexpected chat_id=%s expected_chat_id=%s",
                message.chat.id,
                self.settings.telegram_source_channel_id,
            )
            return
        if not message.photo:
            logger.info(
                "Ignoring non-photo channel message_id=%s chat_id=%s",
                message.message_id,
                message.chat.id,
            )
            return
        logger.info(
            "Received photo channel post message_id=%s media_group_id=%s caption_present=%s",
            message.message_id,
            message.media_group_id,
            bool(message.caption),
        )
        await self.album_buffer.add(message)

    async def handle_callback(self, callback: CallbackQuery) -> None:
        if callback.from_user.id != self.settings.telegram_admin_user_id:
            logger.warning(
                "Unauthorized callback from user=%s data=%s",
                callback.from_user.id,
                callback.data,
            )
            await callback.answer("Unauthorized", show_alert=True)
            return
        if callback.data is None:
            await callback.answer()
            return

        _, action, raw_post_id = callback.data.split(":")
        post_id = int(raw_post_id)
        logger.info("Admin callback action=%s post_id=%s", action, post_id)

        if action == "publish_all":
            bundle = await self.publisher.publish(post_id, ["x", "tumblr"])
        elif action == "publish_x":
            bundle = await self.publisher.publish(post_id, ["x"])
        elif action == "publish_tumblr":
            bundle = await self.publisher.publish(post_id, ["tumblr"])
        elif action == "retry":
            bundle = await self.publisher.retry_failed(post_id)
        elif action == "reject":
            self.db.mark_rejected(post_id)
            bundle = self.db.get_post_bundle(post_id)
        else:
            bundle = self.db.get_post_bundle(post_id)

        if callback.message is not None:
            logger.info(
                "Updating admin message for post_id=%s status=%s",
                post_id,
                bundle.post.status,
            )
            await callback.message.edit_text(
                build_status_text(bundle),
                reply_markup=self._build_keyboard(bundle),
            )
        await callback.answer("Updated")

    async def _ingest_messages(self, messages: list[Message]) -> None:
        first_message = messages[0]
        logger.info(
            "Processing buffered Telegram post message_id=%s media_group_id=%s item_count=%s",
            first_message.message_id,
            first_message.media_group_id,
            len(messages),
        )
        if self.db.get_post_by_source(first_message.chat.id, first_message.message_id):
            logger.info(
                "Skipping already-ingested Telegram post chat_id=%s message_id=%s",
                first_message.chat.id,
                first_message.message_id,
            )
            return

        caption = next((message.caption for message in messages if message.caption), "") or ""
        media_entries: list[dict[str, str | int]] = []
        for index, message in enumerate(messages, start=1):
            if not message.photo:
                logger.info(
                    "Skipping non-photo message inside album message_id=%s",
                    message.message_id,
                )
                continue
            photo = message.photo[-1]
            logger.info(
                "Downloading Telegram photo post_message_id=%s item_index=%s file_unique_id=%s",
                first_message.message_id,
                index,
                photo.file_unique_id,
            )
            local_path = await self.storage.download_telegram_file(
                self.bot,
                telegram_post_id=first_message.message_id,
                sort_order=index,
                file_id=photo.file_id,
                file_unique_id=photo.file_unique_id,
            )
            media_entries.append(
                {
                    "telegram_file_id": photo.file_id,
                    "telegram_file_unique_id": photo.file_unique_id,
                    "file_path": str(local_path),
                    "sort_order": index,
                    "mime_type": "image/jpeg",
                }
            )

        if not media_entries:
            logger.warning(
                "No media entries created for Telegram post message_id=%s",
                first_message.message_id,
            )
            return

        bundle = self.db.create_post(
            telegram_chat_id=first_message.chat.id,
            telegram_message_id=first_message.message_id,
            telegram_media_group_id=first_message.media_group_id,
            caption_text=caption,
            content_type="album" if len(media_entries) > 1 else "photo",
            media_entries=media_entries,
        )
        logger.info(
            "Created local post_id=%s from Telegram message_id=%s media_count=%s",
            bundle.post.id,
            first_message.message_id,
            bundle.post.media_count,
        )
        logger.info("Sending approval preview for post_id=%s to admin", bundle.post.id)
        await self.bot.send_message(
            self.settings.telegram_admin_user_id,
            build_preview_text(bundle),
            reply_markup=self._build_keyboard(bundle),
        )

    def _build_keyboard(self, bundle) -> InlineKeyboardMarkup:
        rows: list[list[InlineKeyboardButton]] = []
        if bundle.post.status in {"pending", "partial", "failed"}:
            rows.append(
                [
                    InlineKeyboardButton(
                        text="Publish All",
                        callback_data=f"post:publish_all:{bundle.post.id}",
                    ),
                    InlineKeyboardButton(
                        text="Reject",
                        callback_data=f"post:reject:{bundle.post.id}",
                    ),
                ]
            )
            rows.append(
                [
                    InlineKeyboardButton(
                        text="Publish X",
                        callback_data=f"post:publish_x:{bundle.post.id}",
                    ),
                    InlineKeyboardButton(
                        text="Publish Tumblr",
                        callback_data=f"post:publish_tumblr:{bundle.post.id}",
                    ),
                ]
            )
        if any(attempt.status == "failed" for attempt in bundle.attempts.values()):
            rows.append(
                [
                    InlineKeyboardButton(
                        text="Retry Failed",
                        callback_data=f"post:retry:{bundle.post.id}",
                    )
                ]
            )
        rows.append(
            [
                InlineKeyboardButton(
                    text="Refresh",
                    callback_data=f"post:refresh:{bundle.post.id}",
                )
            ]
        )
        return InlineKeyboardMarkup(inline_keyboard=rows)

    def _is_admin_message(self, message: Message) -> bool:
        return (
            message.chat.type == "private"
            and message.from_user is not None
            and message.from_user.id == self.settings.telegram_admin_user_id
        )
