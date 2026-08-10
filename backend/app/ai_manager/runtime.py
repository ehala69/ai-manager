"""Runtime assembly for AI Manager V2 without Telegram side effects."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.ai_manager.adapters.local_db import LocalDbStoreAdapter
from app.ai_manager.agent import AIManagerAgent, OpenRouterDecisionClient
from app.ai_manager.logs.decision_logger import AIDecisionLogger
from app.ai_manager.memory.repository import ConversationMemoryRepository
from app.ai_manager.orchestrator import AIManagerOrchestrator
from app.ai_manager.tools.defaults import register_phase3_tools
from app.ai_manager.tools.registry import ToolRegistry
from app.core.config import Settings, get_settings


def build_ai_manager_v2_orchestrator(db: Session, settings: Settings | None = None) -> AIManagerOrchestrator:
    """Build the isolated V2 orchestrator from production configuration."""
    settings = settings or get_settings()
    llm_client = OpenRouterDecisionClient(
        api_key=settings.openrouter_api_key,
        model=settings.openrouter_model,
        base_url=settings.openrouter_base_url,
    )
    registry = register_phase3_tools(ToolRegistry())
    return AIManagerOrchestrator(
        db=db,
        agent=AIManagerAgent(llm_client=llm_client),
        registry=registry,
        store=LocalDbStoreAdapter(db),
        memory_repository=ConversationMemoryRepository(db),
        decision_logger=AIDecisionLogger(db),
    )
