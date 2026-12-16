from datetime import datetime

from sqlalchemy import BigInteger, Text, text
from sqlmodel import Column, Field

from app.agent.constants import ChatRole
from app.common.models import Model


class ChatMessage(Model, table=True):
    """One message of a chat, replayed to the model as context.

    Only the text of each turn is kept, not the tool calls in between:
    the model lists again when it needs fresh IDs.
    """
    __tablename__ = "chat_history"

    id: int | None = Field(default=None, primary_key=True)
    chat_id: int = Field(
        sa_column=Column(BigInteger, nullable=False, index=True)
    )
    role: ChatRole = Field(nullable=False)
    content: str = Field(sa_column=Column(Text, nullable=False))
    created_at: datetime = Field(
        nullable=False,
        sa_column_kwargs={"server_default": text("CURRENT_TIMESTAMP")}
    )

