from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import delete
from sqlmodel import col, select

from app.agent.constants import ChatRole
from app.agent.models import ChatMessage, PendingConfirmation
from app.common.repository import ModelRepository


class ChatMessageRepository(ModelRepository[ChatMessage]):
    """Repository layer for chat history"""
    default_model = ChatMessage

    def get_recent(self, chat_id: int, limit: int) -> Sequence[ChatMessage]:
        """The chat's last `limit` messages, oldest first"""
        statement = (
            select(ChatMessage)
            .where(ChatMessage.chat_id == chat_id)
            .order_by(col(ChatMessage.id).desc())
            .limit(limit)
        )
        return list(reversed(self.session.exec(statement).all()))

    def add_turn(self, chat_id: int, user_text: str, reply: str) -> None:
        """Save a finished turn; a failed one leaves no half behind"""
        self.session.add(
            ChatMessage(chat_id=chat_id, role=ChatRole.USER, content=user_text)
        )
        self.session.add(
            ChatMessage(chat_id=chat_id, role=ChatRole.ASSISTANT, content=reply)
        )
        self.session.commit()

    def delete_older_than(self, cutoff: datetime) -> int:
        """Delete messages created before `cutoff`, without commit"""
        statement = delete(ChatMessage).where(
            col(ChatMessage.created_at) < cutoff
        )
        return self.session.exec(statement).rowcount


class PendingConfirmationRepository(ModelRepository[PendingConfirmation]):
    """Repository layer for deletes awaiting a button press"""
    default_model = PendingConfirmation

    def delete_expired(self, now: datetime) -> int:
        """Delete rows whose buttons expired unpressed, without commit"""
        statement = delete(PendingConfirmation).where(
            col(PendingConfirmation.expires_at) < now
        )
        return self.session.exec(statement).rowcount
