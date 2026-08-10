"""manager replies message attribution

Revision ID: 0006_manager_replies
Revises: 0005_crm_phase1
Create Date: 2026-06-06
"""

import sqlalchemy as sa
from alembic import op

revision = "0006_manager_replies"
down_revision = "0005_crm_phase1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    message_columns = {column["name"] for column in inspector.get_columns("messages")}
    if "sender_type" not in message_columns:
        op.add_column("messages", sa.Column("sender_type", sa.String(length=32), nullable=True))
    if "author_user_id" not in message_columns:
        op.add_column("messages", sa.Column("author_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    message_columns = {column["name"] for column in inspector.get_columns("messages")}
    if "author_user_id" in message_columns:
        op.drop_column("messages", "author_user_id")
    if "sender_type" in message_columns:
        op.drop_column("messages", "sender_type")
