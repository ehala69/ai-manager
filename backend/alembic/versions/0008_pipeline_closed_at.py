"""pipeline closed timestamp

Revision ID: 0008_pipeline_closed_at
Revises: 0007_escalation_workflow
Create Date: 2026-06-07
"""

import sqlalchemy as sa
from alembic import op

revision = "0008_pipeline_closed_at"
down_revision = "0007_escalation_workflow"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    lead_columns = {column["name"] for column in inspector.get_columns("leads")}
    if "closed_at" not in lead_columns:
        op.add_column("leads", sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    lead_columns = {column["name"] for column in inspector.get_columns("leads")}
    if "closed_at" in lead_columns:
        op.drop_column("leads", "closed_at")
