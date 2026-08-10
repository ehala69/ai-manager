from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.ai_manager.memory.repository import ConversationMemoryRepository
from app.ai_manager.schemas import AIManagerResult, ConversationMemorySnapshot, ConversationStage, PresentedOption, ToolResult
from app.db.models import Base, LeadEvent, Message, MessageDirection
from app.services.leads import save_inbound_message
from app.services.message_processing import process_customer_message


def make_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def save_inbound(db, update_id: str, text: str):
    lead, message, created = save_inbound_message(
        db,
        {
            "update_id": update_id,
            "message_id": update_id,
            "text": text,
            "telegram_user_id": "42",
            "telegram_chat_id": "42",
            "telegram_username": "buyer",
            "chat_type": "private",
            "name": "Buyer",
        },
    )
    assert created is True
    return lead, message


def test_v2_greeting_like_message_replies_privately(monkeypatch) -> None:
    db = make_db()
    lead, message = save_inbound(db, "v2-flow-1", "Здравствуйте")
    sent = []

    class FakeOrchestrator:
        async def handle_message(self, **kwargs):
            return AIManagerResult(
                actions_executed=[
                    ToolResult(tool="search_products", data={"products": [{"id": "p1", "name": "Known Product"}]})
                ]
            )

    monkeypatch.setattr("app.services.message_processing.build_ai_manager_v2_orchestrator", lambda db: FakeOrchestrator())
    monkeypatch.setattr("app.services.message_processing.send_user_message", lambda chat_id, text: sent.append((chat_id, text)) or True)

    reply = process_customer_message(db, lead, message)

    assert "Known Product" in reply
    assert sent == [("42", reply)]
    assert db.scalar(select(Message).where(Message.direction == MessageDirection.out, Message.sender_type == "bot")) is not None


def test_v2_takeover_active_blocks_automation(monkeypatch) -> None:
    db = make_db()
    lead, message = save_inbound(db, "v2-flow-2", "Нужна мука")
    lead.takeover_active = True
    db.commit()
    sent = []
    monkeypatch.setattr("app.services.message_processing.build_ai_manager_v2_orchestrator", lambda db: (_ for _ in ()).throw(AssertionError("V2 must not run")))
    monkeypatch.setattr("app.services.message_processing.send_user_message", lambda chat_id, text: sent.append((chat_id, text)) or True)

    result = process_customer_message(db, lead, message)

    assert result == "takeover"
    assert sent == []
    assert db.scalar(select(Message).where(Message.direction == MessageDirection.out, Message.sender_type == "bot")) is None


def test_v2_multi_turn_product_quantity_contact_flow(monkeypatch) -> None:
    db = make_db()
    sent = []

    class ScenarioOrchestrator:
        async def handle_message(self, **kwargs):
            repo = ConversationMemoryRepository(db)
            text = kwargs["user_message"].lower()
            if "10" in text:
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
            if "первая" in text:
                repo.save(
                    kwargs["client_id"],
                    ConversationMemorySnapshot(
                        stage=ConversationStage.collecting_quantity,
                        selected_product_id="p1",
                        selected_product_name="Flour 10kg",
                    ),
                )
                return AIManagerResult(
                    actions_executed=[ToolResult(tool="select_presented_option", data={"selected_product_name": "Flour 10kg"})]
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
    monkeypatch.setattr("app.services.message_processing.send_user_message", lambda chat_id, text: sent.append((chat_id, text)) or True)

    lead, first = save_inbound(db, "v2-flow-3", "Что есть по 10 кг?")
    first_reply = process_customer_message(db, lead, first)
    _, second = save_inbound(db, "v2-flow-4", "первая")
    second_reply = process_customer_message(db, lead, second)
    _, third = save_inbound(db, "v2-flow-5", "5 мешков")
    third_reply = process_customer_message(db, lead, third)

    memory = ConversationMemoryRepository(db).load(lead.client_id)
    assert "Flour 10kg" in first_reply
    assert "Какое количество" in second_reply
    assert "телефон" in third_reply
    assert memory.selected_product_id == "p1"
    assert memory.selected_quantity == "5 мешков"
    assert len(sent) == 3
    assert len(list(db.scalars(select(Message).where(Message.direction == MessageDirection.out, Message.sender_type == "bot")))) == 3
    assert list(db.scalars(select(LeadEvent).where(LeadEvent.event_type == "message_out")))
