"""Default Phase 3 tool registration for AI Manager V2."""

from __future__ import annotations

from app.ai_manager.tools import leads, products
from app.ai_manager.tools.registry import ToolRegistry


def register_phase3_tools(registry: ToolRegistry) -> ToolRegistry:
    """Register only Phase 3 product and memory tools."""
    registry.register("list_brands", products.list_brands)
    registry.register("search_products", products.search_products)
    registry.register("get_product_details", products.get_product_details)
    registry.register("select_presented_option", products.select_presented_option)
    registry.register("check_stock", products.check_stock)
    registry.register("save_quantity", leads.save_quantity)
    registry.register("save_customer_contact", leads.save_customer_contact)
    return registry
