from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.ai_manager.schemas import AIManagerResult, ToolResult
from app.db.models import Base, Client
from app.services.leads import get_or_create_client, save_inbound_message
from app.services.message_processing import process_customer_message


def make_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def test_private_message_updates_user_chat_id_when_group_chat_was_seen_first() -> None:
    db = make_db()
    client = get_or_create_client(db, "42", "-100group", "Arman", "group")
    db.commit()
    assert client.telegram_chat_id == "-100group"

    same_client = get_or_create_client(db, "42", "42", "Arman", "private")
    db.commit()

    assert same_client.id == client.id
    assert same_client.telegram_chat_id == "42"


def test_inbound_private_message_preserves_private_reply_target() -> None:
    db = make_db()
    db.add(Client(telegram_user_id="42", telegram_chat_id="-100group", name="Arman"))
    db.commit()

    lead, message, created = save_inbound_message(
        db,
        {
            "update_id": "1",
            "message_id": "10",
            "text": "/start",
            "telegram_user_id": "42",
            "telegram_chat_id": "42",
            "chat_type": "private",
            "name": "Arman",
        },
    )

    assert created is True
    assert message.lead_id == lead.id
    assert lead.client.telegram_chat_id == "42"


def test_new_inbound_lead_starts_with_assistant_enabled() -> None:
    db = make_db()

    lead, _message, created = save_inbound_message(
        db,
        {
            "update_id": "assistant-default-1",
            "message_id": "assistant-default-1",
            "text": "здравствуйте",
            "telegram_user_id": "42",
            "telegram_chat_id": "42",
            "chat_type": "private",
            "name": "Arman",
        },
    )

    assert created is True
    assert lead.takeover_active is False
    assert lead.needs_manager is False


class FakeOrchestrator:
    async def handle_message(self, **kwargs):
        return AIManagerResult(
            actions_executed=[ToolResult(tool="search_products", data={"products": [{"id": "p1", "name": "Known Product"}]})]
        )


def test_v2_sends_user_reply_to_private_chat_not_group(monkeypatch) -> None:
    db = make_db()
    lead, message, _ = save_inbound_message(
        db,
        {
            "update_id": "2",
            "message_id": "11",
            "text": "/start",
            "telegram_user_id": "42",
            "telegram_chat_id": "42",
            "chat_type": "private",
            "name": "Arman",
        },
    )
    sent_user_messages = []
    sent_manager_notifications = []

    monkeypatch.setattr("app.services.message_processing.build_ai_manager_v2_orchestrator", lambda db: FakeOrchestrator())
    monkeypatch.setattr("app.services.message_processing.send_user_message", lambda chat_id, text: sent_user_messages.append((chat_id, text)) or True)
    monkeypatch.setattr("app.services.escalation.notify_manager_group", lambda lead: sent_manager_notifications.append(lead.id) or True)

    process_customer_message(db, lead, message)

    assert sent_user_messages
    assert sent_user_messages[0][0] == "42"
    assert all(chat_id != "-1002322551191" for chat_id, _ in sent_user_messages)
    assert sent_manager_notifications == []
