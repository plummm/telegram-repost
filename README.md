# oneclick-post

Telegram-driven cross-posting bot for reposting photo posts from one Telegram channel into X and Tumblr after manual approval in Telegram.

## Overview

The bot does the following:

- Watches one Telegram source channel for new `photo` posts and photo albums
- Downloads images locally and stores post metadata in SQLite
- Sends an approval message to your private Telegram chat with inline buttons
- Publishes approved posts to Tumblr as one photo post
- Publishes approved posts to X, splitting albums into chunks of 4 images and appending `[i/N]`
- Tracks partial failures and lets you retry only failed platforms

## MVP scope

Current MVP limitations:

- New Telegram posts only
- Photos and photo albums only
- Edited Telegram posts are ignored
- Telegram files/documents are ignored, even if they are images
- Caption is reused as-is
- One admin user, one source channel, one X account, one Tumblr blog

## Requirements

- Python `3.12+`
- A Telegram bot token from `@BotFather`
- One Telegram source channel where the bot is an admin
- X developer credentials with posting permission
- Tumblr app credentials and OAuth tokens

## Environment Variables

Copy `.env.example` to `.env` and fill in the values below.

### Telegram

- `TELEGRAM_BOT_TOKEN`
  - Bot token from `@BotFather`
- `TELEGRAM_ADMIN_USER_ID`
  - Your personal Telegram numeric user ID
- `TELEGRAM_SOURCE_CHANNEL_ID`
  - Numeric Telegram channel ID for the source channel, usually like `-100...`

### Tumblr

- `TUMBLR_CONSUMER_KEY`
- `TUMBLR_CONSUMER_SECRET`
- `TUMBLR_OAUTH_TOKEN`
- `TUMBLR_OAUTH_TOKEN_SECRET`
- `TUMBLR_BLOG_IDENTIFIER`
  - Supported forms:
  - `myblog`
  - `myblog.tumblr.com`
  - `www.tumblr.com/myblog`

### X

- `X_API_KEY`
- `X_API_SECRET`
- `X_ACCESS_TOKEN`
- `X_ACCESS_TOKEN_SECRET`
- `X_BEARER_TOKEN`
  - Optional for the current implementation

### Storage / App Settings

- `DATABASE_URL`
  - Default: `sqlite:///data/app.db`
- `STORAGE_DIR`
  - Default: `storage`
- `ALBUM_COLLECTION_WINDOW_SECONDS`
  - Default: `2.5`

Example:

```env
TELEGRAM_BOT_TOKEN=123456:example
TELEGRAM_ADMIN_USER_ID=123456789
TELEGRAM_SOURCE_CHANNEL_ID=-1001234567890

TUMBLR_CONSUMER_KEY=...
TUMBLR_CONSUMER_SECRET=...
TUMBLR_OAUTH_TOKEN=...
TUMBLR_OAUTH_TOKEN_SECRET=...
TUMBLR_BLOG_IDENTIFIER=myblog.tumblr.com

X_API_KEY=...
X_API_SECRET=...
X_ACCESS_TOKEN=...
X_ACCESS_TOKEN_SECRET=...

DATABASE_URL=sqlite:///data/app.db
STORAGE_DIR=storage
ALBUM_COLLECTION_WINDOW_SECONDS=2.5
```

## Telegram Setup

1. Create a bot with `@BotFather`.
2. Add that bot to your source channel.
3. Promote the bot to `admin` in the source channel.
4. Start a private chat with the bot.
5. Put your own user ID into `TELEGRAM_ADMIN_USER_ID`.
6. Put the source channel numeric ID into `TELEGRAM_SOURCE_CHANNEL_ID`.

Notes:

- The bot only accepts approval actions from the configured admin user.
- The bot only ingests posts from the configured source channel.
- If you send an image as a Telegram file/document, the current MVP will ignore it.

## Local Development

Create and activate a virtual environment, then install dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

Run the bot:

```bash
python -m app.main
```

You should see startup logs showing:

- configured source channel ID
- configured admin user ID
- whether X is enabled
- whether Tumblr is enabled

## Docker Usage

Build the image from the project root:

```bash
docker build -t oneclick-post:latest .
```

Run the container with persistent storage:

```bash
docker run -d \
  --name oneclick-post \
  --restart unless-stopped \
  --env-file .env \
  -v "$(pwd)/data:/app/data" \
  -v "$(pwd)/storage:/app/storage" \
  oneclick-post:latest
```

View logs:

```bash
docker logs -f oneclick-post
```

Stop and remove the container:

```bash
docker stop oneclick-post
docker rm oneclick-post
```

Tag and push to a registry:

```bash
docker tag oneclick-post:latest your-dockerhub-name/oneclick-post:latest
docker push your-dockerhub-name/oneclick-post:latest
```

## Docker Compose Usage

This repo also includes `docker-compose.yml` for simpler deployment.

Start the service:

```bash
docker compose up -d --build
```

View logs:

```bash
docker compose logs -f
```

Restart the service:

```bash
docker compose restart
```

Stop the service:

```bash
docker compose down
```

Rebuild after code changes:

```bash
docker compose up -d --build
```

The compose file already mounts persistent directories for:

- `./data`
- `./storage`

## Telegram Commands

- `/start`
  - Confirms the bot is alive in your private admin chat
- `/pending`
  - Shows unpublished or partially failed posts
- `/status <post_id>`
  - Shows the status of a specific post
- `/debug`
  - Shows current configured source channel ID, admin user ID, and whether X/Tumblr are enabled

## Approval Flow

When you post a new image or photo album in the source channel:

1. The bot downloads the media.
2. The bot creates a local post record in SQLite.
3. The bot sends you an approval preview in your private chat.
4. You choose one of the inline buttons:
   - `Publish All`
   - `Publish X`
   - `Publish Tumblr`
   - `Reject`
   - `Retry Failed`
   - `Refresh`

## Publishing Rules

### X

- `1-4` images: one X post
- More than `4` images: a reply thread of multiple X posts
- Each post in the thread uses the full original caption plus `[i/N]`

### Tumblr

- A Telegram album is posted as one Tumblr photo post with the original caption

## How To Test

Recommended test flow:

1. Start the bot.
2. Send `/start` in your private bot chat.
3. Send `/debug` and verify the source channel ID.
4. Post a single image with a caption in the source channel.
5. Confirm you receive an approval message.
6. Tap `Publish All`.
7. Check X and Tumblr for the new post.
8. Post a 5+ image album and verify X splits the thread correctly.

If something fails:

- run `/pending`
- run `/status <post_id>`
- check terminal or Docker logs for the exact step that failed

## Troubleshooting

### `/pending` says "No pending or failed posts"

Usually one of these is true:

- `TELEGRAM_SOURCE_CHANNEL_ID` is wrong
- the bot is not an admin in the source channel
- the post was sent in a different channel
- the post was sent as a Telegram file/document instead of a photo

Use `/debug` and inspect the logs.

### X works but Tumblr fails

Check:

- `TUMBLR_BLOG_IDENTIFIER`
- `TUMBLR_OAUTH_TOKEN`
- `TUMBLR_OAUTH_TOKEN_SECRET`
- Tumblr app permissions

The logs will show both the configured blog identifier and the normalized blog value used by the API.

### The bot does not respond in private chat

Check:

- `TELEGRAM_BOT_TOKEN`
- `TELEGRAM_ADMIN_USER_ID`
- that you are messaging the same bot whose token you configured

## Storage

By default:

- SQLite database: `data/app.db`
- Downloaded media: `storage/`

Make sure both directories are persisted when running in Docker.
