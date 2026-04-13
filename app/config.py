from functools import lru_cache
from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    telegram_bot_token: str
    telegram_admin_user_id: int
    telegram_source_channel_id: int

    tumblr_consumer_key: str | None = None
    tumblr_consumer_secret: str | None = None
    tumblr_oauth_token: str | None = None
    tumblr_oauth_token_secret: str | None = None
    tumblr_blog_identifier: str | None = None

    x_api_key: str | None = None
    x_api_secret: str | None = None
    x_access_token: str | None = None
    x_access_token_secret: str | None = None
    x_bearer_token: str | None = None

    database_url: str = "sqlite:///data/app.db"
    storage_dir: Path = Path("storage")
    album_collection_window_seconds: float = 2.5

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("storage_dir", mode="before")
    @classmethod
    def expand_storage_dir(cls, value: str | Path) -> Path:
        return Path(value).expanduser()

    @property
    def sqlite_path(self) -> Path:
        prefix = "sqlite:///"
        if not self.database_url.startswith(prefix):
            raise ValueError("Only sqlite:/// paths are supported in this MVP")
        return Path(self.database_url.removeprefix(prefix)).expanduser()

    @property
    def tumblr_enabled(self) -> bool:
        return all(
            [
                self.tumblr_consumer_key,
                self.tumblr_consumer_secret,
                self.tumblr_oauth_token,
                self.tumblr_oauth_token_secret,
                self.tumblr_blog_identifier,
            ]
        )

    @property
    def x_enabled(self) -> bool:
        return all(
            [
                self.x_api_key,
                self.x_api_secret,
                self.x_access_token,
                self.x_access_token_secret,
            ]
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    settings.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
    return settings
