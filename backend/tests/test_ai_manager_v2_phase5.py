import asyncio
import json
import subprocess
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.ai_manager.adapters.local_db import LocalDbStoreAdapter
from app.ai_manager.agent import AIManagerAgent
from app.ai_manager.logs.decision_logger import AIDecisionLogger
from app.ai_manager.memory.repository import ConversationMemoryRepository
from app.ai_manager.orchestrator import AIManagerOrchestrator
from app.ai_manager.schemas import (
    AIAction,
    AIDecision,
    ConversationMemorySnapshot,
    ConversationStage,
    CustomerIntent,
    PresentedOption,
    ToolResult,
)
from app.ai_manager.tools.context import ToolContext
from app.ai_manager.tools.registry import ToolRegistry
from app.ai_manager.tools.defaults import register_phase3_tools
from app.db.models import AiDecisionLog, Base, Client, Lead
from app.db.seed_catalog import seed_demo_catalog


def make_db(seed_catalog: bool = True):
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    TestingSessionLocal = sessionmaker(bind=engine)
    db = TestingSessionLocal()
    if seed_catalog:
        seed_demo_catalog(db)
    return db


def make_client_and_lead(db):
    client = Client(
        telegram_user_id="9001",
        telegram_chat_id="9001",
        telegram_username="phase5_user",
        name="Phase Five",
    )
    db.add(client)
    db.flush()

    lead = Lead(
        client_id=client.id,
        source="telegram",
        status="new",
        summary="phase 5 test lead",
    )
    db.add(lead)
    db.commit()
    return client, lead


class FakeAgent:
    """Test double that returns a fixed decision without calling an LLM."""

    def __init__(self, decision: AIDecision):
        self.decision = decision
        self.calls: list[dict[str, Any]] = []

    def decide(
        self,
        *,
        user_message: str,
        recent_messages: list[dict[str, Any]] | None,
        memory: ConversationMemorySnapshot,
        available_tools: list[str] | None = None,
        registry: ToolRegistry | None = None,
        business_rules: dict[str, Any] | None = None,
    ) -> AIDecision:
        self.calls.append(
            {
                "user_message": user_message,
                "recent_messages": recent_messages,
                "memory": memory,
                "available_tools": available_tools,
                "registry": registry,
                "business_rules": business_rules,
            }
        )
        return self.decision


class FakeLLMClient:
    """Test LLM client that returns raw text without network access."""

    def __init__(self, raw_text: str):
        self.raw_text = raw_text
        self.calls: list[list[dict[str, str]]] = []

    def complete(self, messages: list[dict[str, str]], response_format: dict[str, Any] | None = None) -> str:
        self.calls.append(messages)
        return self.raw_text


def make_orchestrator(db, agent, registry: ToolRegistry | None = None) -> AIManagerOrchestrator:
    registry = registry or register_phase3_tools(ToolRegistry())
    return AIManagerOrchestrator(
        db=db,
        agent=agent,
        registry=registry,
        store=LocalDbStoreAdapter(db),
        memory_repository=ConversationMemoryRepository(db),
        decision_logger=AIDecisionLogger(db),
    )


def latest_log(db) -> AiDecisionLog:
    return db.execute(select(AiDecisionLog).order_by(AiDecisionLog.id.desc())).scalars().first()


def test_product_search_action_saves_options_and_logs_decision():
    db = make_db()
    client, lead = make_client_and_lead(db)
    decision = AIDecision(
        stage=ConversationStage.product_search,
        intent=CustomerIntent.product_search,
        confidence=0.9,
        actions=[AIAction(tool="search_products", args={"query": "100pudov"})],
    )
    orchestrator = make_orchestrator(db, FakeAgent(decision))

    result = asyncio.run(
        orchestrator.handle_message(
            lead_id=lead.id,
            client_id=client.id,
            user_message="Нужен 100pudov",
        )
    )
    db.commit()

    memory = ConversationMemoryRepository(db).load(client.id)
    log = latest_log(db)

    assert result.error is None
    assert result.actions_executed[0].tool == "search_products"
    assert memory.last_presented_options
    assert memory.last_presented_options[0].id
    assert log is not None
    assert json.loads(log.decision_json)["actions"][0]["tool"] == "search_products"


def test_select_presented_option_saves_selected_product_and_stage():
    db = make_db()
    client, lead = make_client_and_lead(db)
    memory_repo = ConversationMemoryRepository(db)
    memory_repo.save(
        client.id,
        ConversationMemorySnapshot(
            stage=ConversationStage.choosing_product,
            last_presented_options=[
                PresentedOption(index=1, id="product-1", title="Цемент 10 кг")
            ],
        ),
    )
    db.commit()

    decision = AIDecision(
        stage=ConversationStage.choosing_product,
        intent=CustomerIntent.product_selection,
        confidence=0.8,
        actions=[AIAction(tool="select_presented_option", args={"option_index": 1})],
    )
    orchestrator = make_orchestrator(db, FakeAgent(decision))

    result = asyncio.run(
        orchestrator.handle_message(
            lead_id=lead.id,
            client_id=client.id,
            user_message="первая",
        )
    )
    db.commit()

    memory = memory_repo.load(client.id)
    assert result.error is None
    assert memory.selected_product_id == "product-1"
    assert memory.selected_product_name == "Цемент 10 кг"
    assert memory.stage == ConversationStage.collecting_quantity


def test_invalid_ai_decision_fallback_is_logged_and_handoff_required():
    db = make_db()
    client, lead = make_client_and_lead(db)
    llm = FakeLLMClient("not json")
    agent = AIManagerAgent(llm_client=llm, prompt_template="Return JSON only.")
    orchestrator = make_orchestrator(db, agent)

    result = asyncio.run(
        orchestrator.handle_message(
            lead_id=lead.id,
            client_id=client.id,
            user_message="что-нибудь",
        )
    )
    db.commit()

    log = latest_log(db)
    logged_decision = json.loads(log.decision_json)
    assert result.handoff_required is True
    assert result.actions_executed == []
    assert logged_decision["handoff"]["required"] is True
    assert logged_decision["handoff"]["reason"] == "invalid_ai_decision"


def test_unknown_tool_validation_logs_failure_and_does_not_mutate_memory():
    db = make_db()
    client, lead = make_client_and_lead(db)
    memory_repo = ConversationMemoryRepository(db)
    memory_repo.save(client.id, ConversationMemorySnapshot(stage=ConversationStage.choosing_product))
    db.commit()

    decision = AIDecision(
        stage=ConversationStage.ready_for_order,
        intent=CustomerIntent.order_request,
        confidence=0.7,
        actions=[AIAction(tool="unknown_tool", args={})],
    )
    orchestrator = make_orchestrator(db, FakeAgent(decision))

    result = asyncio.run(
        orchestrator.handle_message(
            lead_id=lead.id,
            client_id=client.id,
            user_message="оформите",
        )
    )
    db.commit()

    memory = memory_repo.load(client.id)
    log = latest_log(db)
    logged_decision = json.loads(log.decision_json)

    assert result.handoff_required is True
    assert result.error == "validation_failed"
    assert result.actions_executed == []
    assert result.validation_errors
    assert memory.stage == ConversationStage.choosing_product
    assert log.error == "validation_failed"
    assert logged_decision["validation_errors"][0]["code"] == "unknown_tool"


def test_tool_exception_is_caught_stops_remaining_actions_and_logs_error():
    db = make_db(seed_catalog=False)
    client, lead = make_client_and_lead(db)
    after_called = {"value": False}

    async def boom_tool(args: dict[str, Any], context: ToolContext) -> ToolResult:
        raise RuntimeError("boom")

    async def after_tool(args: dict[str, Any], context: ToolContext) -> ToolResult:
        after_called["value"] = True
        return ToolResult(tool="after_boom", ok=True)

    registry = ToolRegistry()
    registry.register("boom", boom_tool)
    registry.register("after_boom", after_tool)
    decision = AIDecision(
        stage=ConversationStage.idle,
        intent=CustomerIntent.unknown,
        confidence=0.5,
        actions=[AIAction(tool="boom", args={}), AIAction(tool="after_boom", args={})],
    )
    orchestrator = make_orchestrator(db, FakeAgent(decision), registry)

    result = asyncio.run(
        orchestrator.handle_message(
            lead_id=lead.id,
            client_id=client.id,
            user_message="trigger",
        )
    )
    db.commit()

    log = latest_log(db)
    assert result.error == "tool_exception:boom:RuntimeError"
    assert result.actions_executed == []
    assert after_called["value"] is False
    assert log.error == "tool_exception:boom:RuntimeError"


def test_multiple_actions_execute_in_order_with_memory_reload():
    db = make_db(seed_catalog=False)
    client, lead = make_client_and_lead(db)
    second_saw_memory = {"value": None}

    async def save_quantity_first(args: dict[str, Any], context: ToolContext) -> ToolResult:
        snapshot = context.memory.model_copy(update={"selected_quantity": "5 мешков"})
        ConversationMemoryRepository(context.db).save(context.client_id, snapshot)
        return ToolResult(tool="save_quantity_first", ok=True)

    async def observe_quantity_second(args: dict[str, Any], context: ToolContext) -> ToolResult:
        second_saw_memory["value"] = context.memory.selected_quantity
        return ToolResult(
            tool="observe_quantity_second",
            ok=True,
            data={"selected_quantity": context.memory.selected_quantity},
        )

    registry = ToolRegistry()
    registry.register("save_quantity_first", save_quantity_first)
    registry.register("observe_quantity_second", observe_quantity_second)
    decision = AIDecision(
        stage=ConversationStage.collecting_quantity,
        intent=CustomerIntent.quantity_provided,
        confidence=0.8,
        actions=[
            AIAction(tool="save_quantity_first", args={}),
            AIAction(tool="observe_quantity_second", args={}),
        ],
    )
    orchestrator = make_orchestrator(db, FakeAgent(decision), registry)

    result = asyncio.run(
        orchestrator.handle_message(
            lead_id=lead.id,
            client_id=client.id,
            user_message="5 мешков",
        )
    )
    db.commit()

    assert result.error is None
    assert [tool_result.tool for tool_result in result.actions_executed] == [
        "save_quantity_first",
        "observe_quantity_second",
    ]
    assert second_saw_memory["value"] == "5 мешков"
    assert result.actions_executed[1].data["selected_quantity"] == "5 мешков"


def test_orchestrator_flushes_but_does_not_commit():
    db = make_db()
    client, lead = make_client_and_lead(db)
    decision = AIDecision(
        stage=ConversationStage.product_search,
        intent=CustomerIntent.product_search,
        confidence=0.9,
        actions=[AIAction(tool="search_products", args={"query": "100pudov"})],
    )
    orchestrator = make_orchestrator(db, FakeAgent(decision))

    asyncio.run(
        orchestrator.handle_message(
            lead_id=lead.id,
            client_id=client.id,
                user_message="Нужен 100pudov",
        )
    )

    assert db.execute(select(func.count(AiDecisionLog.id))).scalar_one() == 1
    db.rollback()
    assert db.execute(select(func.count(AiDecisionLog.id))).scalar_one() == 0


def test_production_import_isolation_remains_clean():
    repo_root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [
            "rg",
            "-n",
            "ai_manager",
            "backend/app/workers",
            "backend/app/main.py",
        ],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 1
    assert result.stdout == ""
