"""followup reminder tracking

Revision ID: 0010_followup_reminders
Revises: 0009_offers
Create Date: 2026-06-07
"""

import sqlalchemy as sa
from alembic import op

revision = "0010_followup_reminders"
down_revision = "0009_offers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    lead_columns = {column["name"] for column in inspector.get_columns("leads")}
    if "follow_up_reminder_sent_at" not in lead_columns:
        op.add_column("leads", sa.Column("follow_up_reminder_sent_at", sa.DateTime(timezone=True), nullable=True))
    if "follow_up_reminder_count" not in lead_columns:
        op.add_column("leads", sa.Column("follow_up_reminder_count", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    lead_columns = {column["name"] for column in inspector.get_columns("leads")}
    if "follow_up_reminder_count" in lead_columns:
        op.drop_column("leads", "follow_up_reminder_count")
    if "follow_up_reminder_sent_at" in lead_columns:
        op.drop_column("leads", "follow_up_reminder_sent_at")
