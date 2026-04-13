from __future__ import annotations

from app.models import PostBundle


def build_preview_text(bundle: PostBundle) -> str:
    caption = bundle.post.caption_text or "(no caption)"
    x_chunks = max(1, (bundle.post.media_count + 3) // 4)
    return (
        f"Post #{bundle.post.id}\n"
        f"Type: {bundle.post.content_type}\n"
        f"Images: {bundle.post.media_count}\n"
        f"Status: {bundle.post.status}\n"
        f"X split posts: {x_chunks}\n\n"
        f"Caption:\n{caption}"
    )


def build_status_text(bundle: PostBundle) -> str:
    lines = [
        f"Post #{bundle.post.id} status: {bundle.post.status}",
        f"Media count: {bundle.post.media_count}",
    ]
    for platform, attempt in bundle.attempts.items():
        line = f"- {platform}: {attempt.status} (attempts: {attempt.attempt_count})"
        if attempt.last_error and attempt.status == "failed":
            line += f"\n  error: {attempt.last_error}"
        lines.append(line)
    return "\n".join(lines)
