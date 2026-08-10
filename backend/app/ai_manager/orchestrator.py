"""Isolated AI Manager V2 orchestrator for Phase 5 tests."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.ai_manager.adapters.base import StoreAdapter
from app.ai_manager.agent import AIManagerAgent
from app.ai_manager.logs.decision_logger import AIDecisionLogger
from app.ai_manager.memory.repository import ConversationMemoryRepository
from app.ai_manager.schemas import AIDecision, AIManagerResult, ConversationMemorySnapshot, ToolResult
from app.ai_manager.tools.context import ToolContext
from app.ai_manager.tools.registry import ToolRegistry
from app.ai_manager.validators.action_validator import ActionValidator


class AIManagerOrchestrator:
    """Coordinates isolated V2 memory, agent decisions, validation, tools, and logs."""

    def __init__(
        self,
        *,
        db: Session,
        agent: AIManagerAgent,
        registry: ToolRegistry,
        store: StoreAdapter,
        memory_repository: ConversationMemoryRepository,
        decision_logger: AIDecisionLogger,
    ) -> None:
        """Store injected dependencies; no production runtime wiring is performed."""
        self.db = db
        self.agent = agent
        self.registry = registry
        self.store = store
        self.memory_repository = memory_repository
        self.decision_logger = decision_logger

    async def handle_message(
        self,
        *,
        user_message: str,
        lead_id: str,
        client_id: str,
        recent_messages: list[dict[str, Any]] | list[str] | None = None,
        business_rules: dict[str, Any] | None = None,
        channel: str = "test",
        request_metadata: dict[str, Any] | None = None,
    ) -> AIManagerResult:
        """Handle one isolated V2 turn without Telegram, commits, or production imports."""
        state_before = self.memory_repository.load(client_id)
        decision = self.agent.decide(
            user_message=user_message,
            recent_messages=recent_messages or [],
            memory=state_before,
            registry=self.registry,
            business_rules=business_rules or {},
        )
        validation = ActionValidator(self.registry, db=self.db).validate(decision, state_before)
        if not validation.ok:
            validation_errors = [error.model_dump(mode="json") for error in validation.errors]
            state_after = self.memory_repository.load(client_id)
            self._log_turn(
                lead_id=lead_id,
                client_id=client_id,
                user_message=user_message,
                state_before=state_before,
                decision=decision,
                tool_results=[],
                state_after=state_after,
                error="validation_failed",
                validation_errors=validation_errors,
            )
            return AIManagerResult(
                intent=decision.intent,
                actions_executed=[],
                state_patch={},
                handoff_required=True,
                handoff_reason="validation_failed",
                error="validation_failed",
                validation_errors=validation_errors,
            )

        executed: list[ToolResult] = []
        current_memory = state_before
        error: str | None = None
        for action in decision.actions:
            context = ToolContext(
                db=self.db,
                lead_id=lead_id,
                client_id=client_id,
                memory=current_memory,
                store=self.store,
                channel=channel,
                request_metadata=request_metadata or {},
            )
            try:
                raw_result = await self.registry.execute(action.tool, action.args, context)
                tool_result = raw_result if isinstance(raw_result, ToolResult) else ToolResult.model_validate(raw_result)
                executed.append(tool_result)
                current_memory = self.memory_repository.load(client_id)
            except Exception as exc:
                error = f"tool_exception:{action.tool}:{type(exc).__name__}"
                break

        state_after = self.memory_repository.load(client_id)
        self._log_turn(
            lead_id=lead_id,
            client_id=client_id,
            user_message=user_message,
            state_before=state_before,
            decision=decision,
            tool_results=executed,
            state_after=state_after,
            error=error,
            validation_errors=[],
        )
        return AIManagerResult(
            intent=decision.intent,
            actions_executed=executed,
            state_patch={},
            handoff_required=decision.handoff.required,
            handoff_reason=decision.handoff.reason,
            handoff_summary=decision.handoff.summary,
            error=error,
            validation_errors=[],
        )

    def _log_turn(
        self,
        *,
        lead_id: str,
        client_id: str,
        user_message: str,
        state_before: ConversationMemorySnapshot,
        decision: AIDecision,
        tool_results: list[ToolResult],
        state_after: ConversationMemorySnapshot,
        error: str | None,
        validation_errors: list[dict[str, Any]],
    ) -> None:
        """Write a decision log record through the injected logger without committing."""
        decision_payload = decision.model_dump(mode="json")
        if validation_errors:
            decision_payload["validation_errors"] = validation_errors
        self.decision_logger.log_decision(
            {
                "lead_id": lead_id,
                "client_id": client_id,
                "user_message": user_message,
                "stage_before": state_before.stage.value,
                "state_before": state_before.model_dump(mode="json"),
                "decision": decision_payload,
                "tool_calls": [action.model_dump(mode="json") for action in decision.actions],
                "tool_results": [result.model_dump(mode="json") for result in tool_results],
                "stage_after": state_after.stage.value,
                "state_after": state_after.model_dump(mode="json"),
                "confidence": decision.confidence,
                "error": error,
            }
        )
