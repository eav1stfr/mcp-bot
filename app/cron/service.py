from datetime import timedelta

from sqlmodel import Session

from app.agent.repository import (
    ChatMessageRepository,
    PendingConfirmationRepository,
)
from app.bot.repository import ProcessedUpdateRepository
from app.common.utils import get_now_utc
from app.config.cron_config import config
from app.cron.schemas import CleanupRetrieve


class Service:
    """Housekeeping run by Vercel's daily cron"""

    def __init__(self, session: Session):
        self.session = session

    def cleanup(self) -> CleanupRetrieve:
        """Delete rows nobody needs anymore, in one transaction.

        Safe to run any number of times: Vercel may skip a day or call
        twice, and the next run catches up.
        """
        now = get_now_utc()
        result = CleanupRetrieve(
            chat_history=ChatMessageRepository(
                self.session
            ).delete_older_than(
                now - timedelta(days=config.CHAT_HISTORY_RETENTION_DAYS)
            ),
            pending_confirmations=PendingConfirmationRepository(
                self.session
            ).delete_expired(now),
            processed_updates=ProcessedUpdateRepository(
                self.session
            ).delete_older_than(
                now - timedelta(days=config.PROCESSED_UPDATES_RETENTION_DAYS)
            ),
        )
        self.session.commit()
        return result
