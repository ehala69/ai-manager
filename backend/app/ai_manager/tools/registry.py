"""Registry for backend-owned AI Manager V2 tools."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from app.ai_manager.schemas import ToolResult
from app.ai_manager.tools.context import ToolContext

ToolHandler = Callable[[dict[str, Any], ToolContext], Awaitable[ToolResult | dict[str, Any]]]


class UnknownToolError(KeyError):
    """Raised when AI Manager V2 requests a tool that is not registered."""

    def __init__(self, name: str) -> None:
        """Create an unknown-tool error for the requested tool name."""
        super().__init__(f"Unknown AI Manager V2 tool: {name}")
        self.name = name


class ToolRegistry:
    """Holds named backend tool handlers and executes only known tools."""

    def __init__(self) -> None:
        """Create an empty tool registry."""
        self._tools: dict[str, ToolHandler] = {}

    def register(self, name: str, handler: ToolHandler) -> None:
        """Register an async handler under a tool name."""
        if not name:
            raise ValueError("Tool name is required")
        self._tools[name] = handler

    def has(self, name: str) -> bool:
        """Return whether a tool name is registered."""
        return name in self._tools

    def get(self, name: str) -> ToolHandler:
        """Return a registered tool handler or raise UnknownToolError."""
        try:
            return self._tools[name]
        except KeyError as exc:
            raise UnknownToolError(name) from exc

    async def execute(self, name: str, args: dict[str, Any], context: ToolContext) -> ToolResult | dict[str, Any]:
        """Execute a registered tool handler with validated context."""
        handler = self.get(name)
        return await handler(args, context)

