"""assistant mode default enabled

Revision ID: 0012_assistant_mode_default
Revises: 0011_ai_manager_v2_memory
Create Date: 2026-06-08
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0012_assistant_mode_default"
down_revision = "0011_ai_manager_v2_memory"
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Ensure new and currently open leads start with assistant automation enabled."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "leads" not in set(inspector.get_table_names()):
        return

    columns = {column["name"] for column in inspector.get_columns("leads")}
    if "takeover_active" in columns:
        op.alter_column("leads", "takeover_active", server_default=sa.false(), existing_type=sa.Boolean(), existing_nullable=False)
    if "needs_manager" in columns:
        op.alter_column("leads", "needs_manager", server_default=sa.false(), existing_type=sa.Boolean(), existing_nullable=False)

    bind.execute(
        sa.text(
            """
            UPDATE leads
            SET takeover_active = false,
                needs_manager = false,
                handoff_resolved_at = COALESCE(handoff_resolved_at, now())
            WHERE status NOT IN ('closed', 'lost')
            """
        )
    )


def downgrade() -> None:
    """Remove the server defaults without restoring previous runtime lead state."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "leads" not in set(inspector.get_table_names()):
        return

    columns = {column["name"] for column in inspector.get_columns("leads")}
    if "takeover_active" in columns:
        op.alter_column("leads", "takeover_active", server_default=None, existing_type=sa.Boolean(), existing_nullable=False)
    if "needs_manager" in columns:
        op.alter_column("leads", "needs_manager", server_default=None, existing_type=sa.Boolean(), existing_nullable=False)
