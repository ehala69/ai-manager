"""reliable telegram flow

Revision ID: 0004_tg_reliable
Revises: 0003_conv_catalog
Create Date: 2026-06-06
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_tg_reliable"
down_revision = "0003_conv_catalog"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    lead_columns = {column["name"] for column in inspector.get_columns("leads")}
    if "manager_notification_status" not in lead_columns:
        op.add_column("leads", sa.Column("manager_notification_status", sa.String(length=32), nullable=True))

    state_columns = {column["name"] for column in inspector.get_columns("conversation_states")}
    if "clarify_options_json" not in state_columns:
        op.add_column("conversation_states", sa.Column("clarify_options_json", sa.Text(), nullable=True))
    if "last_clarification_at" not in state_columns:
        op.add_column("conversation_states", sa.Column("last_clarification_at", sa.DateTime(timezone=True), nullable=True))

    if "telegram_updates" not in set(inspector.get_table_names()):
        op.create_table(
            "telegram_updates",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("update_id", sa.String(length=64), nullable=False),
            sa.Column("message_id", sa.String(length=64), nullable=True),
            sa.Column(
                "status",
                sa.Enum("processing", "processed", "failed", name="telegramupdatestatus"),
                nullable=False,
                server_default="processing",
            ),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("update_id"),
        )
        op.create_index("ix_telegram_updates_update_id", "telegram_updates", ["update_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "telegram_updates" in set(inspector.get_table_names()):
        op.drop_index("ix_telegram_updates_update_id", table_name="telegram_updates")
        op.drop_table("telegram_updates")
    state_columns = {column["name"] for column in inspector.get_columns("conversation_states")}
    if "last_clarification_at" in state_columns:
        op.drop_column("conversation_states", "last_clarification_at")
    if "clarify_options_json" in state_columns:
        op.drop_column("conversation_states", "clarify_options_json")
    lead_columns = {column["name"] for column in inspector.get_columns("leads")}
    if "manager_notification_status" in lead_columns:
        op.drop_column("leads", "manager_notification_status")
    if bind.dialect.name == "postgresql":
        sa.Enum("processing", "processed", "failed", name="telegramupdatestatus").drop(bind, checkfirst=True)
