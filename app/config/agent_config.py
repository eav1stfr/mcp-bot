from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class AgentConfig(BaseSettings):
    OPENAI_API_KEY: SecretStr | None = None
    """From platform.openai.com (billed separately from ChatGPT). Unset,
    the first free-text message fails; commands keep working"""

    LLM_MODEL: str = "gpt-5.4-mini"
    LLM_REASONING_EFFORT: Literal["none", "low", "medium", "high"] = "low"
    """How much the model thinks before answering; more costs more output
    tokens. 'none' is fastest and cheapest"""

    AGENT_MAX_ITERATIONS: int = 5
    """Model calls in one turn; each tool round trip is one more"""

    CHAT_HISTORY_LIMIT: int = 20
    """Past messages of the chat sent with each new one"""

    CONFIRMATION_TTL_MINUTES: int = 30
    """How long a delete button stays valid"""

    model_config = SettingsConfigDict(
        extra="ignore",
        env_file=Path(__file__).parent.parent.parent / ".env",
        env_file_encoding="utf-8",
    )


config = AgentConfig()
