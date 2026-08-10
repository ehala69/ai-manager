"""conversation state and catalog search metadata

Revision ID: 0003_conv_catalog
Revises: 0002_demo_flour_catalog
Create Date: 2026-06-06
"""

from __future__ import annotations

import json

import sqlalchemy as sa
from alembic import op

from app.data.demo_catalog import DEMO_PRODUCTS

revision = "0003_conv_catalog"
down_revision = "0002_demo_flour_catalog"
branch_labels = None
depends_on = None

CONVERSATION_STATUSES = (
    "idle",
    "consult",
    "collecting",
    "need_spec",
    "need_qty",
    "need_city",
    "need_phone",
    "confirm",
    "handed_off",
    "paused",
)


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    product_columns = {column["name"] for column in inspector.get_columns("products")}
    client_columns = {column["name"] for column in inspector.get_columns("clients")}
    if "telegram_username" not in client_columns:
        op.add_column("clients", sa.Column("telegram_username", sa.String(length=255), nullable=True))
    if "aliases" not in product_columns:
        op.add_column("products", sa.Column("aliases", sa.Text(), nullable=True))
    if "search_text" not in product_columns:
        op.add_column("products", sa.Column("search_text", sa.Text(), nullable=True))
    if "is_demo" not in product_columns:
        op.add_column("products", sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()))

    table_names = set(inspector.get_table_names())
    if "conversation_states" not in table_names:
        op.create_table(
            "conversation_states",
            sa.Column("id", sa.String(length=36), primary_key=True),
            sa.Column("client_id", sa.String(length=36), sa.ForeignKey("clients.id"), nullable=False),
            sa.Column("telegram_user_id", sa.String(length=64), nullable=True),
            sa.Column("telegram_chat_id", sa.String(length=64), nullable=True),
            sa.Column("intent", sa.String(length=128), nullable=True),
            sa.Column("product_query", sa.Text(), nullable=True),
            sa.Column("matched_product_sku", sa.String(length=128), nullable=True),
            sa.Column("matched_product_name", sa.String(length=255), nullable=True),
            sa.Column("quantity_value", sa.Numeric(12, 2), nullable=True),
            sa.Column("quantity_unit", sa.String(length=64), nullable=True),
            sa.Column("pack_weight_kg", sa.Numeric(8, 2), nullable=True),
            sa.Column("budget_kzt", sa.Numeric(12, 2), nullable=True),
            sa.Column("city", sa.String(length=255), nullable=True),
            sa.Column("phone", sa.String(length=64), nullable=True),
            sa.Column("contact_via_telegram_only", sa.Boolean(), nullable=False, server_default=sa.false()),
            sa.Column("customer_name", sa.String(length=255), nullable=True),
            sa.Column("language", sa.String(length=16), nullable=True),
            sa.Column("summary", sa.Text(), nullable=True),
            sa.Column("confidence", sa.Numeric(4, 3), nullable=True),
            sa.Column(
                "status",
                sa.Enum(*CONVERSATION_STATUSES, name="conversationstatus"),
                nullable=False,
                server_default="idle",
            ),
            sa.Column("last_message_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
            sa.UniqueConstraint("client_id"),
        )
        op.create_index("ix_conversation_states_client_id", "conversation_states", ["client_id"])
        op.create_index("ix_conversation_states_telegram_user_id", "conversation_states", ["telegram_user_id"])
        op.create_index("ix_conversation_states_telegram_chat_id", "conversation_states", ["telegram_chat_id"])

    for item in DEMO_PRODUCTS:
        bind.execute(
            sa.text(
                """
                UPDATE products
                SET aliases = :aliases,
                    search_text = :search_text,
                    is_demo = true
                WHERE id = :id OR sku = :id OR slug = :id
                """
            ),
            {
                "id": item["slug"],
                "aliases": json.dumps(_aliases(item), ensure_ascii=False),
                "search_text": _search_text(item),
            },
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "conversation_states" in set(inspector.get_table_names()):
        op.drop_index("ix_conversation_states_telegram_chat_id", table_name="conversation_states")
        op.drop_index("ix_conversation_states_telegram_user_id", table_name="conversation_states")
        op.drop_index("ix_conversation_states_client_id", table_name="conversation_states")
        op.drop_table("conversation_states")
    product_columns = {column["name"] for column in inspector.get_columns("products")}
    client_columns = {column["name"] for column in inspector.get_columns("clients")}
    if "is_demo" in product_columns:
        op.drop_column("products", "is_demo")
    if "search_text" in product_columns:
        op.drop_column("products", "search_text")
    if "aliases" in product_columns:
        op.drop_column("products", "aliases")
    if "telegram_username" in client_columns:
        op.drop_column("clients", "telegram_username")
    if bind.dialect.name == "postgresql":
        sa.Enum(*CONVERSATION_STATUSES, name="conversationstatus").drop(bind, checkfirst=True)


def _aliases(item: dict) -> list[str]:
    brand_aliases = {
        "Снежинка": ["snezhinka", "снежынка"],
        "Мастер": ["master"],
        "Цесна": ["cesna", "tsesna"],
        "Дамир": ["damir"],
        "Добрая": ["dobraya"],
        "Пионер": ["pioner", "pioneer"],
        "100 Пудов": ["сто пудов", "100 pudov", "100pudov"],
    }
    grade_aliases = {"в/с": ["вс", "высший сорт", "высшего сорта"], "1с": ["1 с", "первый сорт", "первого сорта"]}
    aliases = list(brand_aliases.get(item["brand"], []))
    aliases += [f"{item['weight_kg']} кг", f"{item['weight_kg']}kg", f"{item['weight_kg']} кило"]
    aliases += grade_aliases.get(item.get("grade"), [])
    return aliases


def _search_text(item: dict) -> str:
    parts = [
        item["name"],
        "мука",
        item["brand"],
        str(item["weight_kg"]),
        f"{item['weight_kg']} кг",
        item.get("grade") or "",
        *_aliases(item),
    ]
    return " ".join(part for part in parts if part).lower().replace("ё", "е")
