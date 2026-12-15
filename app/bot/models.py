from datetime import datetime

from sqlalchemy import BigInteger, text
from sqlmodel import Column, Field

from app.common.models import Model


class ProcessedUpdate(Model, table=True):
    """A Telegram update already handled; Telegram may deliver one twice"""
    __tablename__ = "processed_updates"

    update_id: int = Field(
        sa_column=Column(BigInteger, primary_key=True, autoincrement=False)
    )
    created_at: datetime = Field(
        nullable=False,
        sa_column_kwargs={"server_default": text("CURRENT_TIMESTAMP")}
    )
