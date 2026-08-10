"""crm phase 1 fields

Revision ID: 0005_crm_phase1
Revises: 0004_tg_reliable
Create Date: 2026-06-06
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_crm_phase1"
down_revision = "0004_tg_reliable"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    lead_columns = {column["name"] for column in inspector.get_columns("leads")}
    additions = {
        "priority": sa.Column("priority", sa.String(length=32), nullable=True),
        "next_follow_up_at": sa.Column("next_follow_up_at", sa.DateTime(timezone=True), nullable=True),
        "follow_up_note": sa.Column("follow_up_note", sa.Text(), nullable=True),
        "follow_up_completed_at": sa.Column("follow_up_completed_at", sa.DateTime(timezone=True), nullable=True),
        "last_activity_at": sa.Column("last_activity_at", sa.DateTime(timezone=True), nullable=True),
        "last_contacted_at": sa.Column("last_contacted_at", sa.DateTime(timezone=True), nullable=True),
        "lost_reason": sa.Column("lost_reason", sa.Text(), nullable=True),
    }
    for name, column in additions.items():
        if name not in lead_columns:
            op.add_column("leads", column)

    if "lead_notes" not in set(inspector.get_table_names()):
        op.create_table(
            "lead_notes",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("lead_id", sa.String(length=36), sa.ForeignKey("leads.id"), nullable=False),
            sa.Column("author_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("text", sa.Text(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_lead_notes_lead_id", "lead_notes", ["lead_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "lead_notes" in set(inspector.get_table_names()):
        op.drop_index("ix_lead_notes_lead_id", table_name="lead_notes")
        op.drop_table("lead_notes")

    lead_columns = {column["name"] for column in inspector.get_columns("leads")}
    for name in (
        "lost_reason",
        "last_contacted_at",
        "last_activity_at",
        "follow_up_completed_at",
        "follow_up_note",
        "next_follow_up_at",
        "priority",
    ):
        if name in lead_columns:
            op.drop_column("leads", name)
