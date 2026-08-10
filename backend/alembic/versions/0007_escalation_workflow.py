"""escalation workflow

Revision ID: 0007_escalation_workflow
Revises: 0006_manager_replies
Create Date: 2026-06-06
"""

import sqlalchemy as sa
from alembic import op

revision = "0007_escalation_workflow"
down_revision = "0006_manager_replies"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    lead_columns = {column["name"] for column in inspector.get_columns("leads")}
    additions = {
        "needs_manager": sa.Column("needs_manager", sa.Boolean(), nullable=False, server_default=sa.false()),
        "handoff_reason": sa.Column("handoff_reason", sa.Text(), nullable=True),
        "handoff_at": sa.Column("handoff_at", sa.DateTime(timezone=True), nullable=True),
        "handoff_resolved_at": sa.Column("handoff_resolved_at", sa.DateTime(timezone=True), nullable=True),
        "ai_confidence": sa.Column("ai_confidence", sa.Numeric(5, 3), nullable=True),
    }
    for name, column in additions.items():
        if name not in lead_columns:
            op.add_column("leads", column)


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    lead_columns = {column["name"] for column in inspector.get_columns("leads")}
    for name in ("ai_confidence", "handoff_resolved_at", "handoff_at", "handoff_reason", "needs_manager"):
        if name in lead_columns:
            op.drop_column("leads", name)
