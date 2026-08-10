import json

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.ai_manager.logs.repository import AIDecisionLogRepository
from app.ai_manager.memory.repository import ConversationMemoryRepository
from app.ai_manager.schemas import ConversationMemorySnapshot, ConversationStage, CustomerIntent, PresentedOption, ToolResult
from app.db.models import Base, Client, ConversationState, Lead, Message, MessageDirection


def make_db():
    """Create an in-memory database for Phase 2 repository tests."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def make_client(db) -> Client:
    """Create a client fixture without invoking production Telegram flow."""
    client = Client(id="client-1", telegram_user_id="42", telegram_chat_id="42", name="Buyer")
    db.add(client)
    db.commit()
    return client


def test_memory_repository_round_trips_last_presented_options() -> None:
    """V2 memory persists and reloads presented options as JSON text."""
    db = make_db()
    client = make_client(db)
    repo = ConversationMemoryRepository(db)
    snapshot = ConversationMemorySnapshot(
        stage=ConversationStage.choosing_product,
        intent=CustomerIntent.product_search,
        selected_quantity="5 мешков",
        last_presented_options=[
            PresentedOption(index=1, id="product-1", title="100 Пудов 10кг 1с", price="3200", metadata={"sku": "pudov-10-1s"}),
            PresentedOption(index=2, id="product-2", title="Снежинка 10кг в/с", price="3000", metadata={"sku": "snezhinka-10-vs"}),
        ],
    )

    repo.save(client.id, snapshot)
    db.commit()
    loaded = repo.load(client.id)

    assert loaded.selected_quantity == "5 мешков"
    assert [option.id for option in loaded.last_presented_options] == ["product-1", "product-2"]
    assert loaded.last_presented_options[0].title == "100 Пудов 10кг 1с"
    assert str(loaded.last_presented_options[0].price) == "3200"
    assert loaded.last_presented_options[0].metadata == {"sku": "pudov-10-1s"}


def test_memory_repository_persists_conversation_stage_updates() -> None:
    """V2 stage persists independently from the existing V1 FSM status."""
    db = make_db()
    client = make_client(db)
    repo = ConversationMemoryRepository(db)

    repo.save(client.id, ConversationMemorySnapshot(stage=ConversationStage.choosing_product))
    db.commit()
    assert repo.load(client.id).stage == ConversationStage.choosing_product

    repo.save(client.id, ConversationMemorySnapshot(stage=ConversationStage.collecting_quantity))
    db.commit()
    assert repo.load(client.id).stage == ConversationStage.collecting_quantity


def test_memory_repository_does_not_create_duplicate_conversation_state_rows() -> None:
    """get_or_create_for_client reuses the unique conversation state row."""
    db = make_db()
    client = make_client(db)
    repo = ConversationMemoryRepository(db)

    first = repo.get_or_create_for_client(client)
    second = repo.get_or_create_for_client(client)
    db.commit()

    rows = list(db.scalars(select(ConversationState).where(ConversationState.client_id == client.id)))
    assert first.id == second.id
    assert len(rows) == 1


def test_memory_repository_tolerates_invalid_json_values() -> None:
    """Invalid V2 JSON fields load as safe defaults instead of failing."""
    db = make_db()
    client = make_client(db)
    repo = ConversationMemoryRepository(db)
    state = repo.get_or_create_for_client(client)
    state.last_presented_options_json = ""
    state.missing_fields_json = None
    state.order_draft_json = "{invalid"
    state.last_tool_results_json = '{"not":"a list"}'
    db.commit()

    loaded = repo.load(client.id)

    assert loaded.last_presented_options == []
    assert loaded.missing_fields == []
    assert loaded.order_draft == {}
    assert loaded.last_tool_results == []


def test_memory_repository_ignores_wrong_json_shapes() -> None:
    """Wrong JSON shapes are treated as empty memory fragments."""
    db = make_db()
    client = make_client(db)
    repo = ConversationMemoryRepository(db)
    state = repo.get_or_create_for_client(client)
    state.last_presented_options_json = '{"not":"a list"}'
    state.missing_fields_json = '{"not":"a list"}'
    state.order_draft_json = '["not", "a", "dict"]'
    state.last_tool_results_json = "[1, 2]"
    db.commit()

    loaded = repo.load(client.id)

    assert loaded.last_presented_options == []
    assert loaded.missing_fields == []
    assert loaded.order_draft == {}
    assert loaded.last_tool_results == []


def test_decision_log_repository_persists_structured_json_payloads() -> None:
    """Decision logs store structured decision/debug payloads as parseable JSON text."""
    db = make_db()
    client = make_client(db)
    lead = Lead(id="lead-1", client_id=client.id, source="telegram")
    message = Message(id="message-1", lead_id=lead.id, client_id=client.id, direction=MessageDirection.in_, text="первая")
    db.add_all([lead, message])
    db.commit()

    repo = AIDecisionLogRepository(db)
    log = repo.create(
        lead_id=lead.id,
        client_id=client.id,
        message_id=message.id,
        user_message="первая",
        stage_before=ConversationStage.choosing_product.value,
        state_before={"stage": ConversationStage.choosing_product.value},
        decision={"intent": CustomerIntent.product_selection.value},
        tool_calls=[{"tool": "select_presented_option", "args": {"option_index": 1}}],
        tool_results=[ToolResult(tool="select_presented_option", data={"product_id": "product-1"}).model_dump(mode="json")],
        final_reply="Сколько мешков нужно?",
        stage_after=ConversationStage.collecting_quantity.value,
        state_after={"stage": ConversationStage.collecting_quantity.value},
        confidence=None,
    )
    db.commit()

    loaded = repo.get(log.id)

    assert loaded is not None
    assert loaded.confidence is None
    assert json.loads(loaded.decision_json)["intent"] == CustomerIntent.product_selection.value
    assert json.loads(loaded.tool_calls_json)[0]["tool"] == "select_presented_option"
    assert json.loads(loaded.tool_results_json)[0]["data"]["product_id"] == "product-1"
    assert loaded.stage_before == ConversationStage.choosing_product.value
    assert loaded.stage_after == ConversationStage.collecting_quantity.value

    float_log = repo.create(lead_id=lead.id, client_id=client.id, confidence=0.42)
    db.commit()
    loaded_float = repo.get(float_log.id)

    assert loaded_float is not None
    assert loaded_float.confidence == 0.42
