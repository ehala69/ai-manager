"""Local PostgreSQL-backed adapter for AI Manager V2 product reads."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from sqlalchemy import select

from app.ai_manager.adapters.base import StoreAdapter
from app.ai_manager.schemas import ProductDTO, StockDTO
from app.db.models import Inventory, Product
from app.services.nlu import normalize_text


class LocalDbStoreAdapter(StoreAdapter):
    """Adapter for existing local DB catalog reads used by dormant V2 tools."""

    def __init__(self, db: Any) -> None:
        """Store the DB session for later adapter implementation."""
        self.db = db

    async def search_products(self, query: str, filters: dict[str, Any] | None = None) -> list[ProductDTO]:
        """Return active product DTOs matching normalized product fields."""
        products = list(self.db.scalars(select(Product).where(Product.is_active.is_(True)).order_by(Product.brand, Product.weight_kg, Product.grade, Product.name)))
        tokens = self._query_tokens(query)
        if filters:
            products = self._apply_filters(products, filters)
        if tokens:
            products = [product for product in products if self._matches_query(product, tokens)]
        products = self._apply_pagination(products, filters or {})
        return [self._product_to_dto(product) for product in products]

    async def get_product(self, product_id: str) -> ProductDTO | None:
        """Return an active product by id, sku, or slug."""
        product = self._find_active_product(product_id)
        return self._product_to_dto(product) if product else None

    async def check_stock(self, product_id: str, quantity: int | float | None = None) -> StockDTO:
        """Return known local stock, or unknown quantity for active products without inventory."""
        product = self._find_active_product(product_id)
        if not product:
            return StockDTO(product_id=product_id, available=False, quantity=0, unit=None, message="Product not found")
        inventory_rows = list(self.db.scalars(select(Inventory).where(Inventory.product_id == product.id)))
        if not inventory_rows:
            return StockDTO(product_id=product.id, available=True, quantity=None, unit=product.unit, message="Stock quantity is not tracked")
        total = sum(float(row.qty_available or 0) for row in inventory_rows)
        available = total > 0 if quantity is None else total >= float(quantity)
        return StockDTO(product_id=product.id, available=available, quantity=total, unit=product.unit, message=None)

    async def create_order_draft(self, lead_id: str, data: dict[str, Any]) -> dict[str, Any]:
        """Create a backend-owned order draft in a later phase."""
        raise NotImplementedError("LocalDbStoreAdapter.create_order_draft is not implemented in Phase 1")

    async def update_lead(self, lead_id: str, patch: dict[str, Any]) -> None:
        """Apply a lead patch in a later phase."""
        raise NotImplementedError("LocalDbStoreAdapter.update_lead is not implemented in Phase 1")

    async def notify_manager(self, lead_id: str, message: str) -> bool:
        """Notify the manager group through existing services in a later phase."""
        raise NotImplementedError("LocalDbStoreAdapter.notify_manager is not implemented in Phase 1")

    def _find_active_product(self, product_id: str) -> Product | None:
        """Find an active product by id, sku, then slug."""
        product = self.db.scalar(select(Product).where(Product.id == product_id, Product.is_active.is_(True)))
        if product:
            return product
        product = self.db.scalar(select(Product).where(Product.sku == product_id, Product.is_active.is_(True)))
        if product:
            return product
        if hasattr(Product, "slug"):
            return self.db.scalar(select(Product).where(Product.slug == product_id, Product.is_active.is_(True)))
        return None

    def _product_to_dto(self, product: Product) -> ProductDTO:
        """Map a local Product row into an adapter-neutral DTO."""
        return ProductDTO(
            id=product.id,
            sku=product.sku,
            name=product.name,
            category=product.category_id,
            brand=product.brand,
            weight=f"{_format_decimal(product.weight_kg)} кг" if product.weight_kg is not None else None,
            grade=product.grade,
            price=Decimal(str(product.price_kzt)) if product.price_kzt is not None else None,
            currency="KZT",
            unit=product.unit,
            stock=None,
            description=product.description,
            attributes={
                "slug": product.slug,
                "weight_kg": float(product.weight_kg) if product.weight_kg is not None else None,
                "is_demo": product.is_demo,
            },
        )

    def _matches_query(self, product: Product, tokens: list[str]) -> bool:
        """Return whether every query token is present in normalized product text."""
        haystack = normalize_text(
            " ".join(
                str(part)
                for part in [
                    product.name,
                    product.sku,
                    product.slug,
                    product.brand,
                    product.weight_kg,
                    f"{_format_decimal(product.weight_kg)} кг" if product.weight_kg is not None else None,
                    product.grade,
                    product.search_text,
                ]
                if part is not None
            )
        )
        return all(token in haystack for token in tokens)

    def _apply_filters(self, products: list[Product], filters: dict[str, Any]) -> list[Product]:
        """Apply optional adapter filters to active products."""
        result = products
        if filters.get("brand"):
            result = [product for product in result if product.brand == filters["brand"]]
        if filters.get("grade"):
            result = [product for product in result if product.grade == filters["grade"]]
        if filters.get("weight_kg") is not None:
            result = [product for product in result if product.weight_kg is not None and int(product.weight_kg) == int(filters["weight_kg"])]
        return result

    def _apply_pagination(self, products: list[Product], filters: dict[str, Any]) -> list[Product]:
        """Apply optional offset/limit pagination for catalog browsing tools."""
        try:
            offset = max(0, int(filters.get("offset", 0) or 0))
        except (TypeError, ValueError):
            offset = 0
        raw_limit = filters.get("limit")
        if raw_limit is None:
            return products[offset:]
        try:
            limit = max(1, min(50, int(raw_limit)))
        except (TypeError, ValueError):
            limit = 50
        return products[offset : offset + limit]

    def _query_tokens(self, query: str) -> list[str]:
        """Normalize product search text while ignoring generic catalog-navigation words."""
        stop_words = {
            "а",
            "и",
            "или",
            "у",
            "вас",
            "есть",
            "что",
            "какие",
            "какой",
            "товар",
            "товары",
            "другие",
            "другой",
            "еще",
            "ещё",
            "следующие",
            "покажите",
            "показать",
            "все",
            "всё",
            "ассортимент",
            "каталог",
        }
        return [token for token in normalize_text(query).split() if token and token not in stop_words]


def _format_decimal(value: Any) -> str:
    """Format numeric DB values without trailing .0 when possible."""
    decimal = Decimal(str(value))
    if decimal == decimal.to_integral():
        return str(int(decimal))
    return str(decimal.normalize())
