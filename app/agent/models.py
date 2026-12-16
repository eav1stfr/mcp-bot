from datetime import datetime

from sqlalchemy import BigInteger, Text, text
from sqlmodel import Column, Field, ForeignKey

from app.agent.constants import ChatRole, ConfirmAction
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


class PendingConfirmation(Model, table=True):
    """A delete the agent proposed, waiting for the user's button press"""
    __tablename__ = "pending_confirmations"

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(
        sa_column=Column(
            ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False
        )
    )
    action: ConfirmAction = Field(nullable=False)
    target_id: int = Field(nullable=False)
    description: str = Field(nullable=False, max_length=300)
    """What the button message asks, e.g. 'Delete the movie "Dune"?'"""
    expires_at: datetime = Field(nullable=False)
    created_at: datetime = Field(
        nullable=False,
        sa_column_kwargs={"server_default": text("CURRENT_TIMESTAMP")}
    )
