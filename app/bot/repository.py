from datetime import datetime

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import col

from app.bot.models import ProcessedUpdate
from app.common.repository import ModelRepository


class ProcessedUpdateRepository(ModelRepository[ProcessedUpdate]):
    """Repository layer for the update dedupe table"""
    default_model = ProcessedUpdate

    def claim(self, update_id: int) -> bool:
        """Record the update; False if it was already recorded.

        One statement, so two deliveries racing each other can't both
        win.
        """
        statement = (
            insert(ProcessedUpdate)
            .values(update_id=update_id)
            .on_conflict_do_nothing()
            .returning(ProcessedUpdate.update_id)
        )
        claimed = self.session.execute(statement).scalar_one_or_none()
        self.session.commit()
        return claimed is not None

    def delete_older_than(self, cutoff: datetime) -> int:
        """Delete updates recorded before `cutoff`, without commit"""
        statement = delete(ProcessedUpdate).where(
            col(ProcessedUpdate.created_at) < cutoff
        )
        return self.session.exec(statement).rowcount
