"""Base adapter interface for AI Manager V2 store and CRM access."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from app.ai_manager.schemas import ProductDTO, StockDTO


class StoreAdapter(ABC):
    """Abstract boundary for product, lead, order, and manager operations."""

    @abstractmethod
    async def search_products(self, query: str, filters: dict[str, Any] | None = None) -> list[ProductDTO]:
        """Return products matching a customer query using canonical store data."""
        raise NotImplementedError

    @abstractmethod
    async def get_product(self, product_id: str) -> ProductDTO | None:
        """Return one product DTO by adapter-level product ID."""
        raise NotImplementedError

    @abstractmethod
    async def check_stock(self, product_id: str, quantity: int | float | None = None) -> StockDTO:
        """Return stock availability for a product and optional requested quantity."""
        raise NotImplementedError

    @abstractmethod
    async def create_order_draft(self, lead_id: str, data: dict[str, Any]) -> dict[str, Any]:
        """Create or update a backend-owned order draft for a lead."""
        raise NotImplementedError

    @abstractmethod
    async def update_lead(self, lead_id: str, patch: dict[str, Any]) -> None:
        """Apply a backend-approved lead patch."""
        raise NotImplementedError

    @abstractmethod
    async def notify_manager(self, lead_id: str, message: str) -> bool:
        """Notify a manager channel and return whether delivery was accepted."""
        raise NotImplementedError

