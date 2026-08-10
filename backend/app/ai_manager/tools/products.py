"""Product tools for the dormant AI Manager V2 flow."""

from __future__ import annotations

from typing import Any

from app.ai_manager.memory.repository import ConversationMemoryRepository
from app.ai_manager.schemas import ConversationMemorySnapshot, ConversationStage, PresentedOption, ToolResult
from app.ai_manager.tools.context import ToolContext


async def list_brands(args: dict[str, Any], context: ToolContext) -> ToolResult:
    """List active catalog brands using product data from the store adapter."""
    products = await context.store.search_products("", {"limit": 50})
    brands: dict[str, int] = {}
    for product in products:
        brand = (product.brand or "").strip()
        if brand:
            brands[brand] = brands.get(brand, 0) + 1
    return ToolResult(
        tool="list_brands",
        data={"brands": [{"name": name, "count": count} for name, count in sorted(brands.items())]},
    )


async def search_products(args: dict[str, Any], context: ToolContext) -> ToolResult:
    """Search products through the store adapter and remember presented options."""
    query = str(args.get("query") or "").strip()
    filters = dict(args.get("filters")) if isinstance(args.get("filters"), dict) else {}
    offset = _safe_int(filters.get("offset"), default=0, minimum=0)
    limit = _safe_int(filters.get("limit"), default=5, minimum=1, maximum=10)
    search_filters = {**filters, "offset": offset, "limit": limit + 1}
    products = await context.store.search_products(query, search_filters)
    displayed_products = products[:limit]
    has_more = len(products) > limit
    next_offset = offset + len(displayed_products)
    options = [
        PresentedOption(
            index=index,
            type="product",
            id=product.id,
            title=product.name,
            price=product.price,
            metadata={"sku": product.sku, "brand": product.brand, "unit": product.unit},
        )
        for index, product in enumerate(displayed_products, start=1)
    ]
    result = ToolResult(
        tool="search_products",
        data={
            "products": [product.model_dump(mode="json") for product in displayed_products],
            "count": len(displayed_products),
            "query": query,
            "offset": offset,
            "limit": limit,
            "has_more": has_more,
            "next_offset": next_offset if has_more else None,
        },
    )
    memory = context.memory.model_copy(
        update={
            "stage": ConversationStage.choosing_product if options else context.memory.stage,
            "last_presented_options": options,
            "last_tool_results": [result],
        }
    )
    ConversationMemoryRepository(context.db).save(context.client_id, memory)
    return result


async def get_product_details(args: dict[str, Any], context: ToolContext) -> ToolResult:
    """Return product details for a product id, sku, or slug."""
    product_id = str(args.get("product_id") or "").strip()
    product = await context.store.get_product(product_id)
    return ToolResult(
        tool="get_product_details",
        ok=product is not None,
        data={"product": product.model_dump(mode="json") if product else None},
        error=None if product else "product_not_found",
    )


async def select_presented_option(args: dict[str, Any], context: ToolContext) -> ToolResult:
    """Persist the selected presented product in V2 memory."""
    option_index = int(args.get("option_index", args.get("index")))
    option = next((item for item in context.memory.last_presented_options if item.index == option_index), None)
    if not option:
        return ToolResult(tool="select_presented_option", ok=False, error="option_not_found")
    memory = context.memory.model_copy(
        update={
            "stage": ConversationStage.collecting_quantity,
            "selected_product_id": option.id,
            "selected_product_name": option.title,
        }
    )
    ConversationMemoryRepository(context.db).save(context.client_id, memory)
    return ToolResult(
        tool="select_presented_option",
        data={"selected_product_id": option.id, "selected_product_name": option.title, "option_index": option.index},
    )


async def check_stock(args: dict[str, Any], context: ToolContext) -> ToolResult:
    """Check product stock through the store adapter."""
    product_id = str(args.get("product_id") or context.memory.selected_product_id or "").strip()
    quantity = args.get("quantity")
    stock = await context.store.check_stock(product_id, quantity)
    return ToolResult(tool="check_stock", ok=stock.available, data={"stock": stock.model_dump(mode="json")}, error=None if stock.available else "stock_unavailable")


def _safe_int(value: Any, *, default: int, minimum: int, maximum: int | None = None) -> int:
    """Parse bounded integer tool arguments without trusting model output."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = default
    parsed = max(minimum, parsed)
    if maximum is not None:
        parsed = min(maximum, parsed)
    return parsed
