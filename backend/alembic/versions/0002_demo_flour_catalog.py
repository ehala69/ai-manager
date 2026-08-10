"""demo flour catalog

Revision ID: 0002_demo_flour_catalog
Revises: 0001_initial_schema
Create Date: 2026-06-06
"""

from alembic import op
import sqlalchemy as sa

from app.data.demo_catalog import DEMO_CATEGORY, DEMO_PRODUCTS

revision = "0002_demo_flour_catalog"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    product_columns = {column["name"] for column in inspector.get_columns("products")}
    if "slug" not in product_columns:
        op.add_column("products", sa.Column("slug", sa.String(length=128), nullable=True))
    if "brand" not in product_columns:
        op.add_column("products", sa.Column("brand", sa.String(length=128), nullable=True))
    if "weight_kg" not in product_columns:
        op.add_column("products", sa.Column("weight_kg", sa.Numeric(8, 2), nullable=True))
    if "grade" not in product_columns:
        op.add_column("products", sa.Column("grade", sa.String(length=32), nullable=True))
    if "price_kzt" not in product_columns:
        op.add_column("products", sa.Column("price_kzt", sa.Numeric(12, 2), nullable=True))

    bind.execute(
        sa.text(
            """
            INSERT INTO categories (id, name, parent_id, created_at, updated_at)
            VALUES (:id, :name, NULL, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            ON CONFLICT (id) DO UPDATE SET name = EXCLUDED.name, updated_at = CURRENT_TIMESTAMP
            """
        ),
        DEMO_CATEGORY,
    )
    for item in DEMO_PRODUCTS:
        product_id = item["slug"]
        bind.execute(
            sa.text(
                """
                INSERT INTO products
                    (id, sku, slug, name, category_id, brand, weight_kg, grade, price_kzt, unit, description, is_active, created_at, updated_at)
                VALUES
                    (:id, :sku, :slug, :name, :category_id, :brand, :weight_kg, :grade, :price_kzt, 'мешок', :description, true, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
                ON CONFLICT (id) DO UPDATE SET
                    sku = EXCLUDED.sku,
                    slug = EXCLUDED.slug,
                    name = EXCLUDED.name,
                    category_id = EXCLUDED.category_id,
                    brand = EXCLUDED.brand,
                    weight_kg = EXCLUDED.weight_kg,
                    grade = EXCLUDED.grade,
                    price_kzt = EXCLUDED.price_kzt,
                    unit = EXCLUDED.unit,
                    description = EXCLUDED.description,
                    is_active = true,
                    updated_at = CURRENT_TIMESTAMP
                """
            ),
            {
                "id": product_id,
                "sku": product_id,
                "slug": product_id,
                "name": item["name"],
                "category_id": DEMO_CATEGORY["id"],
                "brand": item["brand"],
                "weight_kg": item["weight_kg"],
                "grade": item["grade"],
                "price_kzt": item["price_kzt"],
                "description": _description(item),
            },
        )
        bind.execute(
            sa.text(
                """
                INSERT INTO prices (id, product_id, min_qty, price, currency, valid_from, valid_to, created_at)
                VALUES (:id, :product_id, 1, :price, 'KZT', NULL, NULL, CURRENT_TIMESTAMP)
                ON CONFLICT (id) DO UPDATE SET price = EXCLUDED.price, currency = 'KZT'
                """
            ),
            {"id": f"{product_id}-price", "product_id": product_id, "price": item["price_kzt"]},
        )


def downgrade() -> None:
    bind = op.get_bind()
    for item in DEMO_PRODUCTS:
        bind.execute(sa.text("DELETE FROM prices WHERE product_id = :id"), {"id": item["slug"]})
        bind.execute(sa.text("DELETE FROM products WHERE id = :id"), {"id": item["slug"]})
    bind.execute(sa.text("DELETE FROM categories WHERE id = :id"), {"id": DEMO_CATEGORY["id"]})


def _description(item: dict) -> str:
    grade = f", сорт {item['grade']}" if item.get("grade") else ""
    return f"Мука {item['brand']}, фасовка {item['weight_kg']} кг{grade}, цена {item['price_kzt']} KZT за мешок."
