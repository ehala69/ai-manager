"""Shared DTOs and decision schemas for the dormant AI Manager V2 flow."""

from __future__ import annotations

from decimal import Decimal
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class ConversationStage(str, Enum):
    """Sales conversation stages understood by AI Manager V2."""

    idle = "idle"
    product_search = "product_search"
    choosing_product = "choosing_product"
    product_selected = "product_selected"
    collecting_quantity = "collecting_quantity"
    collecting_contact = "collecting_contact"
    ready_for_order = "ready_for_order"
    handed_off = "handed_off"
    paused = "paused"


class CustomerIntent(str, Enum):
    """Normalized customer intents used by structured AI decisions."""

    unknown = "unknown"
    greeting = "greeting"
    product_search = "product_search"
    product_selection = "product_selection"
    price_question = "price_question"
    availability_question = "availability_question"
    quantity_provided = "quantity_provided"
    contact_provided = "contact_provided"
    order_request = "order_request"
    manager_request = "manager_request"
    discount_request = "discount_request"
    handoff_request = "handoff_request"


class ProductDTO(BaseModel):
    """Adapter-neutral product representation returned to AI Manager V2."""

    id: str
    sku: str | None = None
    name: str
    category: str | None = None
    brand: str | None = None
    weight: str | None = None
    grade: str | None = None
    price: Decimal | None = None
    currency: str = "KZT"
    unit: str | None = None
    stock: int | None = None
    description: str | None = None
    attributes: dict[str, Any] = Field(default_factory=dict)


class StockDTO(BaseModel):
    """Stock information returned by store adapters without exposing DB rows."""

    product_id: str
    available: bool
    quantity: float | None = None
    unit: str | None = None
    message: str | None = None


class PresentedOption(BaseModel):
    """A numbered option previously shown to the customer."""

    index: int = Field(ge=1)
    type: str = "product"
    id: str
    title: str
    price: Decimal | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class ToolResult(BaseModel):
    """Normalized result envelope returned by executed backend tools."""

    tool: str
    ok: bool = True
    data: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None


class ConversationMemorySnapshot(BaseModel):
    """Read-only memory snapshot used by a single AI Manager V2 turn."""

    stage: ConversationStage = ConversationStage.idle
    intent: CustomerIntent = CustomerIntent.unknown
    selected_product_id: str | None = None
    selected_product_name: str | None = None
    selected_quantity: str | None = None
    last_presented_options: list[PresentedOption] = Field(default_factory=list)
    last_bot_question: str | None = None
    conversation_summary: str | None = None
    missing_fields: list[str] = Field(default_factory=list)
    order_draft: dict[str, Any] = Field(default_factory=dict)
    last_tool_results: list[ToolResult] = Field(default_factory=list)


class AIAction(BaseModel):
    """A single tool call requested by the AI Sales Agent."""

    tool: str
    args: dict[str, Any] = Field(default_factory=dict)


class AIHandoffDecision(BaseModel):
    """Structured handoff request produced by the AI Sales Agent."""

    required: bool = False
    reason: str | None = None
    summary: str | None = None


class AIDecision(BaseModel):
    """Structured model decision validated before backend tools execute it."""

    intent: CustomerIntent = CustomerIntent.unknown
    confidence: float = Field(ge=0, le=1)
    stage: ConversationStage = ConversationStage.idle
    actions: list[AIAction] = Field(default_factory=list)
    state_patch: dict[str, Any] = Field(default_factory=dict)
    handoff: AIHandoffDecision = Field(default_factory=AIHandoffDecision)
    reply_strategy: str = "after_tools"


class AIManagerResult(BaseModel):
    """Result returned by the future AI Manager V2 orchestrator."""

    reply: str = ""
    intent: CustomerIntent = CustomerIntent.unknown
    actions_executed: list[ToolResult] = Field(default_factory=list)
    state_patch: dict[str, Any] = Field(default_factory=dict)
    handoff_required: bool = False
    handoff_reason: str | None = None
    handoff_summary: str | None = None
    error: str | None = None
    validation_errors: list[dict[str, Any]] = Field(default_factory=list)


class ActionValidationError(BaseModel):
    """Validation error for a rejected AI action."""

    action_index: int
    tool: str
    code: str
    message: str


class ActionValidationResult(BaseModel):
    """Aggregate validation result for all actions in an AI decision."""

    ok: bool
    errors: list[ActionValidationError] = Field(default_factory=list)
