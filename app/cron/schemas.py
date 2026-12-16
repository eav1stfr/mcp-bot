from app.common.models import AbstractSchema


class CleanupRetrieve(AbstractSchema):
    """Rows deleted from each table"""
    chat_history: int
    pending_confirmations: int
    processed_updates: int
