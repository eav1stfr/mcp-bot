from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class CronConfig(BaseSettings):
    CRON_SECRET: SecretStr
    """Random string, e.g. `openssl rand -hex 32`. Vercel sends it as
    `Authorization: Bearer <CRON_SECRET>` with every cron call. Required,
    so the app fails at startup instead of serving the endpoint unguarded"""

    CHAT_HISTORY_RETENTION_DAYS: int = 7
    """Older chat_history rows are deleted by the daily cleanup"""

    PROCESSED_UPDATES_RETENTION_DAYS: int = 3
    """Telegram redelivers an update for about a day at most"""

    model_config = SettingsConfigDict(
        extra="ignore",
        env_file=Path(__file__).parent.parent.parent / ".env",
        env_file_encoding="utf-8",
    )


config = CronConfig()
