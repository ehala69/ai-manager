"""ai manager v2 memory and decision logs

Revision ID: 0011_ai_manager_v2_memory
Revises: 0010_followup_reminders
Create Date: 2026-06-07
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0011_ai_manager_v2_memory"
down_revision = "0010_followup_reminders"
branch_labels = None
depends_on = None

CONVERSATION_STATE_COLUMNS = {
    "v2_stage": sa.Column("v2_stage", sa.String(length=64), nullable=True),
    "v2_intent": sa.Column("v2_intent", sa.String(length=128), nullable=True),
    "selected_product_id": sa.Column("selected_product_id", sa.String(length=128), nullable=True),
    "selected_product_name": sa.Column("selected_product_name", sa.String(length=255), nullable=True),
    "selected_quantity": sa.Column("selected_quantity", sa.String(length=255), nullable=True),
    "last_presented_options_json": sa.Column("last_presented_options_json", sa.Text(), nullable=True),
    "last_bot_question": sa.Column("last_bot_question", sa.Text(), nullable=True),
    "conversation_summary": sa.Column("conversation_summary", sa.Text(), nullable=True),
    "missing_fields_json": sa.Column("missing_fields_json", sa.Text(), nullable=True),
    "order_draft_json": sa.Column("order_draft_json", sa.Text(), nullable=True),
    "last_tool_results_json": sa.Column("last_tool_results_json", sa.Text(), nullable=True),
}

AI_DECISION_LOG_INDEXES = (
    "ix_ai_decision_logs_lead_id",
    "ix_ai_decision_logs_client_id",
    "ix_ai_decision_logs_message_id",
    "ix_ai_decision_logs_created_at",
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    table_names = set(inspector.get_table_names())

    state_columns = {column["name"] for column in inspector.get_columns("conversation_states")}
    for name, column in CONVERSATION_STATE_COLUMNS.items():
        if name not in state_columns:
            op.add_column("conversation_states", column)

    if "ai_decision_logs" not in table_names:
        op.create_table(
            "ai_decision_logs",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("lead_id", sa.String(length=36), sa.ForeignKey("leads.id"), nullable=True),
            sa.Column("client_id", sa.String(length=36), sa.ForeignKey("clients.id"), nullable=True),
            sa.Column("message_id", sa.String(length=36), sa.ForeignKey("messages.id"), nullable=True),
            sa.Column("user_message", sa.Text(), nullable=True),
            sa.Column("stage_before", sa.String(length=64), nullable=True),
            sa.Column("state_before_json", sa.Text(), nullable=True),
            sa.Column("decision_json", sa.Text(), nullable=True),
            sa.Column("tool_calls_json", sa.Text(), nullable=True),
            sa.Column("tool_results_json", sa.Text(), nullable=True),
            sa.Column("final_reply", sa.Text(), nullable=True),
            sa.Column("stage_after", sa.String(length=64), nullable=True),
            sa.Column("state_after_json", sa.Text(), nullable=True),
            sa.Column("confidence", sa.Float(), nullable=True),
            sa.Column("error", sa.Text(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_ai_decision_logs_lead_id", "ai_decision_logs", ["lead_id"])
        op.create_index("ix_ai_decision_logs_client_id", "ai_decision_logs", ["client_id"])
        op.create_index("ix_ai_decision_logs_message_id", "ai_decision_logs", ["message_id"])
        op.create_index("ix_ai_decision_logs_created_at", "ai_decision_logs", ["created_at"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    table_names = set(inspector.get_table_names())

    if "ai_decision_logs" in table_names:
        existing_indexes = {index["name"] for index in inspector.get_indexes("ai_decision_logs")}
        for index_name in AI_DECISION_LOG_INDEXES:
            if index_name in existing_indexes:
                op.drop_index(index_name, table_name="ai_decision_logs")
        op.drop_table("ai_decision_logs")

    if "conversation_states" in table_names:
        state_columns = {column["name"] for column in inspector.get_columns("conversation_states")}
        for name in reversed(tuple(CONVERSATION_STATE_COLUMNS)):
            if name in state_columns:
                op.drop_column("conversation_states", name)
