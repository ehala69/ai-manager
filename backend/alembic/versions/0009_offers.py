"""offers and offer items

Revision ID: 0009_offers
Revises: 0008_pipeline_closed_at
Create Date: 2026-06-07
"""

import sqlalchemy as sa
from alembic import op

revision = "0009_offers"
down_revision = "0008_pipeline_closed_at"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    offer_status = sa.Enum("draft", "sent", "accepted", "declined", "expired", name="offerstatus")

    if "offers" not in tables:
        op.create_table(
            "offers",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("lead_id", sa.String(length=36), sa.ForeignKey("leads.id"), nullable=False),
            sa.Column("created_by_user_id", sa.String(length=36), sa.ForeignKey("users.id"), nullable=True),
            sa.Column("status", offer_status, nullable=False),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("currency", sa.String(length=8), nullable=False),
            sa.Column("subtotal_amount", sa.Numeric(12, 2), nullable=False),
            sa.Column("discount_amount", sa.Numeric(12, 2), nullable=False),
            sa.Column("total_amount", sa.Numeric(12, 2), nullable=False),
            sa.Column("note", sa.Text(), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("declined_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_offers_lead_id", "offers", ["lead_id"])
        op.create_index("ix_offers_created_by_user_id", "offers", ["created_by_user_id"])

    if "offer_items" not in tables:
        op.create_table(
            "offer_items",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("offer_id", sa.String(length=36), sa.ForeignKey("offers.id"), nullable=False),
            sa.Column("product_id", sa.String(length=36), sa.ForeignKey("products.id"), nullable=True),
            sa.Column("title", sa.String(length=255), nullable=False),
            sa.Column("sku", sa.String(length=128), nullable=True),
            sa.Column("quantity", sa.Numeric(12, 2), nullable=False),
            sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
            sa.Column("discount_amount", sa.Numeric(12, 2), nullable=False),
            sa.Column("total_amount", sa.Numeric(12, 2), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        )
        op.create_index("ix_offer_items_offer_id", "offer_items", ["offer_id"])


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = set(inspector.get_table_names())
    if "offer_items" in tables:
        op.drop_index("ix_offer_items_offer_id", table_name="offer_items")
        op.drop_table("offer_items")
    if "offers" in tables:
        op.drop_index("ix_offers_created_by_user_id", table_name="offers")
        op.drop_index("ix_offers_lead_id", table_name="offers")
        op.drop_table("offers")
