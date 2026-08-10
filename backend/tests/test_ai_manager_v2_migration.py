from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.ai_manager.agent import AIManagerProviderConfigError, OpenRouterDecisionClient
from app.ai_manager.memory.repository import ConversationMemoryRepository
from app.ai_manager.replies import GREETING_REPLY, NO_ACTION_FALLBACK_REPLY, SAFE_HANDOFF_REPLY, build_v2_customer_reply
from app.ai_manager.schemas import AIManagerResult, ConversationMemorySnapshot, ConversationStage, CustomerIntent, PresentedOption, ToolResult
from app.db.models import Base, LeadEvent, Message, MessageDirection
from app.services.leads import save_inbound_message
from app.services.message_processing import process_customer_message


def make_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def make_settings(*, enabled: bool, fallback: bool = True, shadow: bool = False):
    return SimpleNamespace(
        ai_manager_v2_enabled=enabled,
        ai_manager_v2_fallback_to_v1=fallback,
        ai_manager_v2_shadow_mode=shadow,
        group_id="-100group",
    )


def save_inbound(db, *, update_id: str = "u1", text: str = "hello"):
    lead, message, _ = save_inbound_message(
        db,
        {
            "update_id": update_id,
            "message_id": update_id.replace("u", "m"),
            "text": text,
            "telegram_user_id": "42",
            "telegram_chat_id": "42",
            "chat_type": "private",
            "name": "Buyer",
        },
    )
    return lead, message


class FakeOrchestrator:
    def __init__(self, result: AIManagerResult | None = None, *, error: Exception | None = None, mutate_memory: bool = False):
        self.result = result or AIManagerResult()
        self.error = error
        self.mutate_memory = mutate_memory
        self.calls = []

    async def handle_message(self, **kwargs):
        self.calls.append(kwargs)
        if self.mutate_memory:
            ConversationMemoryRepository(kwargs["request_metadata"]["db"]).save(
                kwargs["client_id"],
                ConversationMemorySnapshot(stage=ConversationStage.collecting_quantity, selected_quantity="shadow-write"),
            )
        if self.error:
            raise self.error
        return self.result


def patch_settings(monkeypatch, *, enabled: bool, fallback: bool = True, shadow: bool = False):
    monkeypatch.setattr("app.services.message_processing.get_settings", lambda: make_settings(enabled=enabled, fallback=fallback, shadow=shadow))


def count_outbound_messages(db) -> int:
    return db.execute(
        select(func.count(Message.id)).where(Message.direction == MessageDirection.out, Message.sender_type == "bot")
    ).scalar_one()


def count_no_reply_events(db) -> int:
    return db.execute(select(func.count(LeadEvent.id)).where(LeadEvent.event_type == "ai_manager_v2_no_reply")).scalar_one()


def test_v2_enabled_by_default_in_settings():
    from app.core.config import Settings

    settings = Settings(_env_file=None)

    assert settings.ai_manager_v2_enabled is True
    assert settings.ai_manager_v2_fallback_to_v1 is False


def test_v2_disabled_skips_ai_without_customer_reply(monkeypatch):
    db = make_db()
    lead, message = save_inbound(db)
    patch_settings(monkeypatch, enabled=False)
    sent = []
    monkeypatch.setattr("app.services.message_processing.send_user_message", lambda chat_id, text: sent.append((chat_id, text)) or True)
    monkeypatch.setattr("app.services.message_processing.build_ai_manager_v2_orchestrator", lambda db: pytest.fail("V2 must not run"))

    result = process_customer_message(db, lead, message)

    assert result == "ai_disabled"
    assert sent == []
    assert count_outbound_messages(db) == 0
    assert db.scalar(select(LeadEvent).where(LeadEvent.event_type == "ai_automation_skipped")) is not None


def test_v2_enabled_uses_v2_and_sends_private_reply(monkeypatch):
    db = make_db()
    lead, message = save_inbound(db, text="100pudov")
    patch_settings(monkeypatch, enabled=True)
    result = AIManagerResult(
        actions_executed=[
            ToolResult(tool="search_products", data={"products": [{"id": "p1", "name": "100 Pudov 10kg"}]})
        ]
    )
    monkeypatch.setattr("app.services.message_processing.build_ai_manager_v2_orchestrator", lambda db: FakeOrchestrator(result))
    sent = []
    monkeypatch.setattr("app.services.message_processing.send_user_message", lambda chat_id, text: sent.append((chat_id, text)) or True)

    reply = process_customer_message(db, lead, message)

    assert "100 Pudov 10kg" in reply
    assert sent == [("42", reply)]
    assert count_outbound_messages(db) == 1


def test_greeting_zdravstvuite_creates_one_private_reply_without_manager_notification(monkeypatch):
    db = make_db()
    lead, message = save_inbound(db, text="здравствуйте")
    patch_settings(monkeypatch, enabled=True)
    result = AIManagerResult(intent=CustomerIntent.greeting)
    monkeypatch.setattr("app.services.message_processing.build_ai_manager_v2_orchestrator", lambda db: FakeOrchestrator(result))
    monkeypatch.setattr("app.services.message_processing.request_handoff", lambda *args, **kwargs: pytest.fail("greeting must not request handoff"))
    sent = []
    monkeypatch.setattr("app.services.message_processing.send_user_message", lambda chat_id, text: sent.append((chat_id, text)) or True)

    reply = process_customer_message(db, lead, message)

    assert reply == GREETING_REPLY
    assert sent == [("42", GREETING_REPLY)]
    assert count_outbound_messages(db) == 1
    assert count_no_reply_events(db) == 0


def test_greeting_privet_creates_one_private_reply(monkeypatch):
    db = make_db()
    lead, message = save_inbound(db, text="привет")
    patch_settings(monkeypatch, enabled=True)
    result = AIManagerResult(intent=CustomerIntent.greeting)
    monkeypatch.setattr("app.services.message_processing.build_ai_manager_v2_orchestrator", lambda db: FakeOrchestrator(result))
    sent = []
    monkeypatch.setattr("app.services.message_processing.send_user_message", lambda chat_id, text: sent.append((chat_id, text)) or True)

    reply = process_customer_message(db, lead, message)

    assert reply == GREETING_REPLY
    assert sent == [("42", GREETING_REPLY)]
    assert count_outbound_messages(db) == 1
    assert count_no_reply_events(db) == 0


def test_unknown_no_action_creates_safe_fallback_reply(monkeypatch):
    db = make_db()
    lead, message = save_inbound(db, text="непонятно")
    patch_settings(monkeypatch, enabled=True)
    result = AIManagerResult(intent=CustomerIntent.unknown)
    monkeypatch.setattr("app.services.message_processing.build_ai_manager_v2_orchestrator", lambda db: FakeOrchestrator(result))
    sent = []
    monkeypatch.setattr("app.services.message_processing.send_user_message", lambda chat_id, text: sent.append((chat_id, text)) or True)

    reply = process_customer_message(db, lead, message)

    assert reply == NO_ACTION_FALLBACK_REPLY
    assert sent == [("42", NO_ACTION_FALLBACK_REPLY)]
    assert count_outbound_messages(db) == 1
    assert count_no_reply_events(db) == 0


def test_v2_missing_openrouter_config_fails_safely_without_v1(monkeypatch):
    db = make_db()
    lead, message = save_inbound(db)
    patch_settings(monkeypatch, enabled=True, fallback=True)
    monkeypatch.setattr(
        "app.services.message_processing.build_ai_manager_v2_orchestrator",
        lambda db: (_ for _ in ()).throw(AIManagerProviderConfigError("missing key")),
    )
    sent = []
    monkeypatch.setattr("app.services.message_processing.send_user_message", lambda chat_id, text: sent.append((chat_id, text)) or True)

    result = process_customer_message(db, lead, message)

    assert result == "v2_failed"
    assert sent == []
    assert db.get(Message, message.id) is not None
    assert count_outbound_messages(db) == 0
    assert db.scalar(select(LeadEvent).where(LeadEvent.event_type == "ai_manager_v2_failed")) is not None


def test_v2_missing_config_without_fallback_sends_no_broken_reply(monkeypatch):
    db = make_db()
    lead, message = save_inbound(db)
    patch_settings(monkeypatch, enabled=True, fallback=False)
    monkeypatch.setattr(
        "app.services.message_processing.build_ai_manager_v2_orchestrator",
        lambda db: (_ for _ in ()).throw(AIManagerProviderConfigError("missing key")),
    )
    sent = []
    monkeypatch.setattr("app.services.message_processing.send_user_message", lambda chat_id, text: sent.append((chat_id, text)) or True)
    monkeypatch.setattr("app.services.escalation.notify_manager_group", lambda lead: pytest.fail("technical failure must not notify manager"))

    result = process_customer_message(db, lead, message)

    assert result == "v2_failed"
    assert sent == []
    assert count_outbound_messages(db) == 0
    assert db.scalar(select(LeadEvent).where(LeadEvent.event_type == "ai_manager_v2_failed")) is not None


def test_v2_failure_rollback_preserves_inbound_message(monkeypatch):
    db = make_db()
    lead, message = save_inbound(db)
    patch_settings(monkeypatch, enabled=True, fallback=True)

    class MutatingFailureOrchestrator:
        async def handle_message(self, **kwargs):
            ConversationMemoryRepository(db).save(
                kwargs["client_id"],
                ConversationMemorySnapshot(stage=ConversationStage.collecting_quantity, selected_quantity="will-rollback"),
            )
            raise RuntimeError("v2 failed")

    monkeypatch.setattr("app.services.message_processing.build_ai_manager_v2_orchestrator", lambda db: MutatingFailureOrchestrator())

    result = process_customer_message(db, lead, message)

    assert result == "v2_failed"
    assert db.get(Message, message.id) is not None
    assert ConversationMemoryRepository(db).load(lead.client_id).selected_quantity is None


def test_shadow_mode_does_not_send_or_mutate_v2_memory(monkeypatch):
    db = make_db()
    lead, message = save_inbound(db)
    patch_settings(monkeypatch, enabled=True, shadow=True)

    class ShadowOrchestrator:
        async def handle_message(self, **kwargs):
            ConversationMemoryRepository(db).save(
                kwargs["client_id"],
                ConversationMemorySnapshot(stage=ConversationStage.collecting_quantity, selected_quantity="shadow-write"),
            )
            return AIManagerResult(actions_executed=[ToolResult(tool="save_quantity", data={"selected_quantity": "shadow-write"})])

    monkeypatch.setattr("app.services.message_processing.build_ai_manager_v2_orchestrator", lambda db: ShadowOrchestrator())
    sent = []
    monkeypatch.setattr("app.services.message_processing.send_user_message", lambda chat_id, text: sent.append((chat_id, text)) or True)

    result = process_customer_message(db, lead, message)

    assert result == "shadow"
    assert sent == []
    assert count_outbound_messages(db) == 0
    assert ConversationMemoryRepository(db).load(lead.client_id).selected_quantity is None


def test_takeover_active_skips_v2_automation(monkeypatch):
    db = make_db()
    lead, message = save_inbound(db)
    lead.takeover_active = True
    db.commit()
    patch_settings(monkeypatch, enabled=True)
    monkeypatch.setattr("app.services.message_processing.build_ai_manager_v2_orchestrator", lambda db: pytest.fail("V2 must not run"))

    result = process_customer_message(db, lead, message)

    assert result == "takeover"
    assert count_outbound_messages(db) == 0


def test_reply_builder_uses_tool_results_without_invented_terms():
    result = AIManagerResult(
        actions_executed=[
            ToolResult(tool="search_products", data={"products": [{"id": "p1", "name": "Known Product"}]})
        ]
    )

    reply = build_v2_customer_reply(result)

    assert "Known Product" in reply
    lowered = reply.lower()
    assert "discount" not in lowered
    assert "delivery" not in lowered
    assert "payment" not in lowered
    assert "скид" not in lowered
    assert "достав" not in lowered
    assert "оплат" not in lowered


def test_reply_builder_greeting_no_action_returns_deterministic_reply():
    reply = build_v2_customer_reply(AIManagerResult(intent=CustomerIntent.greeting))

    assert reply == GREETING_REPLY


def test_reply_builder_unknown_no_action_returns_safe_fallback():
    reply = build_v2_customer_reply(AIManagerResult(intent=CustomerIntent.unknown))

    assert reply == NO_ACTION_FALLBACK_REPLY


def test_reply_builder_handoff_priority_over_greeting():
    reply = build_v2_customer_reply(AIManagerResult(intent=CustomerIntent.greeting, handoff_required=True))

    assert reply == SAFE_HANDOFF_REPLY
    assert reply != GREETING_REPLY


def test_reply_builder_error_priority_over_greeting():
    reply = build_v2_customer_reply(AIManagerResult(intent=CustomerIntent.greeting, error="provider_failed"))

    assert reply is None


def test_reply_builder_validation_priority_over_greeting():
    reply = build_v2_customer_reply(
        AIManagerResult(
            intent=CustomerIntent.greeting,
            validation_errors=[
                {
                    "action_index": 0,
                    "tool": "save_quantity",
                    "code": "missing_quantity",
                    "message": "Quantity is required",
                }
            ],
        )
    )

    assert reply is not None
    assert reply != GREETING_REPLY
    assert "количество" in reply.lower()


def test_openrouter_decision_client_returns_raw_text_without_side_effects(monkeypatch):
    calls = []

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"choices": [{"message": {"content": "{\"intent\":\"unknown\",\"confidence\":0}"}}]}

    def fake_post(url, headers, json, timeout):
        calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        return FakeResponse()

    monkeypatch.setattr("app.ai_manager.agent.httpx.post", fake_post)
    client = OpenRouterDecisionClient(api_key="key", model="model", base_url="https://openrouter.test")

    raw = client.complete([{"role": "user", "content": "hi"}], response_format={"type": "json_object"})

    assert raw == "{\"intent\":\"unknown\",\"confidence\":0}"
    assert calls[0]["url"] == "https://openrouter.test/chat/completions"
    assert calls[0]["json"]["response_format"] == {"type": "json_object"}


def test_openrouter_decision_client_missing_key_is_clean_config_error():
    with pytest.raises(AIManagerProviderConfigError):
        OpenRouterDecisionClient(api_key=None, model="model", base_url="https://openrouter.test")


def test_v2_three_turn_scenario_search_select_quantity(monkeypatch):
    db = make_db()
    patch_settings(monkeypatch, enabled=True)
    sent = []
    monkeypatch.setattr("app.services.message_processing.send_user_message", lambda chat_id, text: sent.append((chat_id, text)) or True)

    class ScenarioOrchestrator:
        async def handle_message(self, **kwargs):
            repo = ConversationMemoryRepository(db)
            if "10" in kwargs["user_message"]:
                repo.save(
                    kwargs["client_id"],
                    ConversationMemorySnapshot(
                        stage=ConversationStage.choosing_product,
                        last_presented_options=[PresentedOption(index=1, id="p1", title="Flour 10kg")],
                    ),
                )
                return AIManagerResult(
                    actions_executed=[
                        ToolResult(tool="search_products", data={"products": [{"id": "p1", "name": "Flour 10kg"}]})
                    ]
                )
            if "первая" in kwargs["user_message"]:
                repo.save(
                    kwargs["client_id"],
                    ConversationMemorySnapshot(
                        stage=ConversationStage.collecting_quantity,
                        selected_product_id="p1",
                        selected_product_name="Flour 10kg",
                        last_presented_options=[PresentedOption(index=1, id="p1", title="Flour 10kg")],
                    ),
                )
                return AIManagerResult(
                    actions_executed=[
                        ToolResult(
                            tool="select_presented_option",
                            data={"selected_product_id": "p1", "selected_product_name": "Flour 10kg"},
                        )
                    ]
                )
            repo.save(
                kwargs["client_id"],
                ConversationMemorySnapshot(
                    stage=ConversationStage.collecting_quantity,
                    selected_product_id="p1",
                    selected_product_name="Flour 10kg",
                    selected_quantity="5 мешков",
                ),
            )
            return AIManagerResult(actions_executed=[ToolResult(tool="save_quantity", data={"selected_quantity": "5 мешков"})])

    monkeypatch.setattr("app.services.message_processing.build_ai_manager_v2_orchestrator", lambda db: ScenarioOrchestrator())

    lead, first = save_inbound(db, update_id="u10", text="Что есть по 10 кг?")
    first_reply = process_customer_message(db, lead, first)
    _, second = save_inbound(db, update_id="u11", text="первая")
    second_reply = process_customer_message(db, lead, second)
    _, third = save_inbound(db, update_id="u12", text="5 мешков")
    third_reply = process_customer_message(db, lead, third)

    memory = ConversationMemoryRepository(db).load(lead.client_id)
    assert "Flour 10kg" in first_reply
    assert "Какое количество" in second_reply
    assert "телефон" in third_reply
    assert memory.selected_product_id == "p1"
    assert memory.selected_quantity == "5 мешков"
    assert len(sent) == 3
