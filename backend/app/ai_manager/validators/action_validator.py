"""Phase 1 action validation for AI Manager V2."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from app.ai_manager.schemas import AIDecision, ActionValidationError, ActionValidationResult, ConversationMemorySnapshot
from app.db.models import Product
from app.ai_manager.tools.registry import ToolRegistry


class ActionValidator:
    """Validates AI-requested actions before backend tools can execute them."""

    def __init__(self, registry: ToolRegistry, db: Any | None = None) -> None:
        """Create a validator using the provided tool registry."""
        self.registry = registry
        self.db = db

    def validate(self, decision: AIDecision, memory: ConversationMemorySnapshot) -> ActionValidationResult:
        """Validate all actions in an AI decision against V2 safety rules."""
        errors: list[ActionValidationError] = []
        for action_index, action in enumerate(decision.actions):
            if not self.registry.has(action.tool):
                errors.append(
                    ActionValidationError(
                        action_index=action_index,
                        tool=action.tool,
                        code="unknown_tool",
                        message=f"Tool '{action.tool}' is not registered.",
                    )
                )
            if action.tool == "select_presented_option":
                errors.extend(self._validate_presented_option_action(action_index, action.tool, action.args, memory))
            if action.tool == "save_quantity":
                errors.extend(self._validate_save_quantity_action(action_index, action.tool, action.args))
            if action.tool == "create_order_draft":
                errors.extend(self._validate_create_order_draft_action(action_index, action.tool, memory))
            errors.extend(self._validate_product_id(action_index, action.tool, action.args))
        return ActionValidationResult(ok=not errors, errors=errors)

    def _validate_presented_option_action(
        self,
        action_index: int,
        tool: str,
        args: dict[str, Any],
        memory: ConversationMemorySnapshot,
    ) -> list[ActionValidationError]:
        """Validate select_presented_option arguments against current memory."""
        if not memory.last_presented_options:
            return [
                ActionValidationError(
                    action_index=action_index,
                    tool=tool,
                    code="missing_presented_options",
                    message="select_presented_option requires last_presented_options.",
                )
            ]
        raw_index = args.get("option_index", args.get("index"))
        if raw_index is None:
            return [
                ActionValidationError(
                    action_index=action_index,
                    tool=tool,
                    code="missing_option_index",
                    message="select_presented_option requires option_index.",
                )
            ]
        try:
            option_index = int(raw_index)
        except (TypeError, ValueError):
            return [
                ActionValidationError(
                    action_index=action_index,
                    tool=tool,
                    code="invalid_option_index",
                    message="option_index must be an integer.",
                )
            ]
        valid_indices = {option.index for option in memory.last_presented_options}
        if option_index not in valid_indices:
            return [
                ActionValidationError(
                    action_index=action_index,
                    tool=tool,
                    code="option_index_out_of_range",
                    message="option_index must reference an existing presented option.",
                )
            ]
        return []

    def _validate_save_quantity_action(self, action_index: int, tool: str, args: dict[str, Any]) -> list[ActionValidationError]:
        """Validate that save_quantity has a non-empty quantity string."""
        quantity = args.get("quantity")
        if not isinstance(quantity, str) or not quantity.strip():
            return [
                ActionValidationError(
                    action_index=action_index,
                    tool=tool,
                    code="missing_quantity",
                    message="save_quantity requires a non-empty quantity string.",
                )
            ]
        return []

    def _validate_create_order_draft_action(self, action_index: int, tool: str, memory: ConversationMemorySnapshot) -> list[ActionValidationError]:
        """Validate create_order_draft preconditions without implementing the tool."""
        errors: list[ActionValidationError] = []
        if not memory.selected_product_id:
            errors.append(
                ActionValidationError(
                    action_index=action_index,
                    tool=tool,
                    code="missing_selected_product",
                    message="create_order_draft requires selected_product_id.",
                )
            )
        if not memory.selected_quantity:
            errors.append(
                ActionValidationError(
                    action_index=action_index,
                    tool=tool,
                    code="missing_quantity",
                    message="create_order_draft requires selected_quantity.",
                )
            )
        contact = memory.order_draft.get("customer_contact")
        if not isinstance(contact, dict) or not contact:
            errors.append(
                ActionValidationError(
                    action_index=action_index,
                    tool=tool,
                    code="missing_customer_contact",
                    message="create_order_draft requires customer_contact in V2 order_draft memory.",
                )
            )
        return errors

    def _validate_product_id(self, action_index: int, tool: str, args: dict[str, Any]) -> list[ActionValidationError]:
        """Reject product_id values that do not resolve to an active product when DB is available."""
        product_id = args.get("product_id")
        if not product_id or self.db is None:
            return []
        exists = self.db.scalar(
            select(Product).where(
                Product.is_active.is_(True),
                (Product.id == str(product_id)) | (Product.sku == str(product_id)) | (Product.slug == str(product_id)),
            )
        )
        if exists:
            return []
        return [
            ActionValidationError(
                action_index=action_index,
                tool=tool,
                code="unknown_product_id",
                message="product_id must reference an active product.",
            )
        ]
