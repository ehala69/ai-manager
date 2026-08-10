from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.db.models import Base, TelegramUpdate, TelegramUpdateStatus
from app.workers import main as worker_main


def make_session_factory():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)


def test_polling_bad_update_goes_to_dlq_and_next_update_continues(monkeypatch) -> None:
    session_factory = make_session_factory()
    calls = {"save": 0}
    dead_letters = []

    monkeypatch.setattr(worker_main, "SessionLocal", session_factory)
    monkeypatch.setattr(
        worker_main,
        "get_updates",
        lambda offset=None: [
            {"update_id": 10, "message": {"message_id": 100, "text": "bad", "chat": {"id": 42, "type": "private"}, "from": {"id": 42}}},
            {"update_id": 11, "message": {"message_id": 101, "text": "ok", "chat": {"id": 42, "type": "private"}, "from": {"id": 42}}},
        ],
    )

    def fake_save_inbound_message(db, parsed):
        calls["save"] += 1
        if parsed["update_id"] == "10":
            raise RuntimeError("boom")
        return object(), object(), False

    def fake_enqueue(queue, payload):
        if queue == "dead_letter":
            dead_letters.append(payload)
        return True

    monkeypatch.setattr(worker_main, "save_inbound_message", fake_save_inbound_message)
    monkeypatch.setattr(worker_main.queue_service, "enqueue", fake_enqueue)

    next_offset = worker_main.poll_telegram_once(None)

    assert next_offset == 12
    assert calls["save"] == 2
    assert dead_letters and dead_letters[0]["update_id"] == "10"
    with session_factory() as db:
        failed = db.scalar(select(TelegramUpdate).where(TelegramUpdate.update_id == "10"))
        processed = db.scalar(select(TelegramUpdate).where(TelegramUpdate.update_id == "11"))
    assert failed.status == TelegramUpdateStatus.failed
    assert processed.status == TelegramUpdateStatus.processed
