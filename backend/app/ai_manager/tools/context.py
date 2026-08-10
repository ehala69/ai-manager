"""Tool execution context for AI Manager V2 backend actions."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.ai_manager.adapters.base import StoreAdapter
from app.ai_manager.schemas import ConversationMemorySnapshot


@dataclass
class ToolContext:
    """Carries per-turn backend context into AI Manager V2 tool handlers."""

    db: Any
    lead_id: str
    client_id: str
    memory: ConversationMemorySnapshot
    store: StoreAdapter
    channel: str = "telegram"
    request_metadata: dict[str, Any] = field(default_factory=dict)

