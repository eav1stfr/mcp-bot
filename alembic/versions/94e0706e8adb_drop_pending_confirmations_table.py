"""drop pending_confirmations table

Revision ID: 94e0706e8adb
Revises: c7d1014b4c23
Create Date: 2026-12-16 15:11:32.840209

"""
from collections.abc import Sequence

import sqlalchemy as sa
import sqlmodel

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '94e0706e8adb'
down_revision: str | Sequence[str] | None = 'c7d1014b4c23'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    # Deletes now happen right away, without Delete/Cancel buttons
    op.drop_table('pending_confirmations')
    sa.Enum(name='confirmaction').drop(op.get_bind())


def downgrade() -> None:
    """Downgrade schema."""
    op.create_table('pending_confirmations',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('action', sa.Enum('DELETE_WISHLIST_ITEM', 'DELETE_MOVIE', 'DELETE_PLACE', 'DELETE_ACTION', name='confirmaction'), nullable=False),
    sa.Column('target_id', sa.Integer(), nullable=False),
    sa.Column('description', sqlmodel.sql.sqltypes.AutoString(length=300), nullable=False),
    sa.Column('expires_at', sqlmodel.sql.sqltypes.UTCDateTime(), nullable=False),
    sa.Column('created_at', sqlmodel.sql.sqltypes.UTCDateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
