"""Memory-only lead tools for AI Manager V2 Phase 3."""

from __future__ import annotations

from typing import Any

from app.ai_manager.memory.repository import ConversationMemoryRepository
from app.ai_manager.schemas import ToolResult
from app.ai_manager.tools.context import ToolContext


async def save_quantity(args: dict[str, Any], context: ToolContext) -> ToolResult:
    """Persist a customer quantity string in V2 memory only."""
    quantity = str(args.get("quantity") or "").strip()
    memory = context.memory.model_copy(update={"selected_quantity": quantity})
    ConversationMemoryRepository(context.db).save(context.client_id, memory)
    return ToolResult(tool="save_quantity", data={"selected_quantity": quantity})


async def save_customer_contact(args: dict[str, Any], context: ToolContext) -> ToolResult:
    """Merge customer contact data into V2 order_draft memory only."""
    contact = args.get("contact")
    if not isinstance(contact, dict):
        contact = {key: value for key, value in args.items() if value is not None}
    order_draft = dict(context.memory.order_draft)
    existing_contact = order_draft.get("customer_contact")
    if not isinstance(existing_contact, dict):
        existing_contact = {}
    order_draft["customer_contact"] = {**existing_contact, **contact}
    memory = context.memory.model_copy(update={"order_draft": order_draft})
    ConversationMemoryRepository(context.db).save(context.client_id, memory)
    return ToolResult(tool="save_customer_contact", data={"customer_contact": order_draft["customer_contact"]})

