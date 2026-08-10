"""Persistence repository for AI Manager V2 conversation memory."""

from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai_manager.schemas import ConversationMemorySnapshot, ConversationStage, CustomerIntent, PresentedOption, ToolResult
from app.db.models import Client, ConversationState, ConversationStatus


class ConversationMemoryRepository:
    """Loads and saves AI Manager V2 memory fields."""

    def __init__(self, db: Session) -> None:
        """Store the DB session; repository methods flush but never commit."""
        self.db = db

    def get_or_create_for_client(self, client: Client) -> ConversationState:
        """Return the single ConversationState row for a client, creating it if absent."""
        state = self.db.scalar(select(ConversationState).where(ConversationState.client_id == client.id))
        if state:
            return state
        state = ConversationState(
            client_id=client.id,
            telegram_user_id=client.telegram_user_id,
            telegram_chat_id=client.telegram_chat_id,
            customer_name=client.name,
            language="ru",
            status=ConversationStatus.idle,
        )
        self.db.add(state)
        self.db.flush()
        return state

    def load(self, client_id: str) -> ConversationMemorySnapshot:
        """Load a V2 memory snapshot for a client, returning defaults when absent."""
        state = self.db.scalar(select(ConversationState).where(ConversationState.client_id == client_id))
        if not state:
            return ConversationMemorySnapshot()
        return ConversationMemorySnapshot(
            stage=self._enum_value(ConversationStage, state.v2_stage, ConversationStage.idle),
            intent=self._enum_value(CustomerIntent, state.v2_intent, CustomerIntent.unknown),
            selected_product_id=state.selected_product_id,
            selected_product_name=state.selected_product_name,
            selected_quantity=state.selected_quantity,
            last_presented_options=self._parse_presented_options(state.last_presented_options_json),
            last_bot_question=state.last_bot_question,
            conversation_summary=state.conversation_summary,
            missing_fields=self._parse_string_list(state.missing_fields_json),
            order_draft=self._parse_dict(state.order_draft_json),
            last_tool_results=self._parse_tool_results(state.last_tool_results_json),
        )

    def save(self, client_id: str, snapshot: ConversationMemorySnapshot) -> ConversationState:
        """Persist only V2 memory columns for a client and flush without committing."""
        client = self.db.get(Client, client_id)
        if not client:
            raise ValueError(f"Client not found: {client_id}")
        state = self.get_or_create_for_client(client)
        state.v2_stage = snapshot.stage.value
        state.v2_intent = snapshot.intent.value
        state.selected_product_id = snapshot.selected_product_id
        state.selected_product_name = snapshot.selected_product_name
        state.selected_quantity = snapshot.selected_quantity
        state.last_presented_options_json = _dump_json([option.model_dump(mode="json") for option in snapshot.last_presented_options])
        state.last_bot_question = snapshot.last_bot_question
        state.conversation_summary = snapshot.conversation_summary
        state.missing_fields_json = _dump_json(snapshot.missing_fields)
        state.order_draft_json = _dump_json(snapshot.order_draft)
        state.last_tool_results_json = _dump_json([result.model_dump(mode="json") for result in snapshot.last_tool_results])
        self.db.flush()
        return state

    def _parse_presented_options(self, raw: str | None) -> list[PresentedOption]:
        """Parse presented options from JSON text with safe fallback."""
        data = _loads_json(raw, [])
        if not isinstance(data, list):
            return []
        options: list[PresentedOption] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            try:
                options.append(PresentedOption.model_validate(item))
            except ValidationError:
                continue
        return options

    def _parse_tool_results(self, raw: str | None) -> list[ToolResult]:
        """Parse tool results from JSON text with safe fallback."""
        data = _loads_json(raw, [])
        if not isinstance(data, list):
            return []
        results: list[ToolResult] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            try:
                results.append(ToolResult.model_validate(item))
            except ValidationError:
                continue
        return results

    def _parse_string_list(self, raw: str | None) -> list[str]:
        """Parse a JSON string list, ignoring invalid or non-string items."""
        data = _loads_json(raw, [])
        if not isinstance(data, list):
            return []
        return [item for item in data if isinstance(item, str)]

    def _parse_dict(self, raw: str | None) -> dict[str, Any]:
        """Parse a JSON object, returning an empty dict for invalid values."""
        data = _loads_json(raw, {})
        return data if isinstance(data, dict) else {}

    def _enum_value(self, enum_type, raw: str | None, default):
        """Parse an enum value with fallback for unknown persisted strings."""
        if not raw:
            return default
        try:
            return enum_type(raw)
        except ValueError:
            return default


def _dump_json(value: Any) -> str:
    """Serialize a value as compact UTF-8 JSON text."""
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _loads_json(raw: str | None, default: Any) -> Any:
    """Load JSON text, tolerating null, empty strings, and invalid JSON."""
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (TypeError, json.JSONDecodeError):
        return default
