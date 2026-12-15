from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class BotConfig(BaseSettings):
    """Required, so a missing value fails at startup rather than letting
    the webhook through unchecked. Only app.bot and scripts import it, so
    Alembic and the seed script still run without them
    """

    TELEGRAM_BOT_TOKEN: SecretStr
    TELEGRAM_WEBHOOK_SECRET: SecretStr
    """Random string given to setWebhook; Telegram sends it back in the
    X-Telegram-Bot-Api-Secret-Token header of every update"""

    model_config = SettingsConfigDict(
        extra="ignore",
        env_file=Path(__file__).parent.parent.parent / ".env",
        env_file_encoding="utf-8",
    )


config = BotConfig()
