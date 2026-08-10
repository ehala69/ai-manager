import json
from datetime import datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import create_session_token, hash_password
from app.db.models import Base, Client, ConversationState, Lead, LeadEvent, LeadNote, LeadStatus, Message, MessageDirection, Offer, OfferStatus, Product, User, UserRole
from app.db.session import get_db
from app.main import create_app
from app.services.followup_reminders import find_overdue_followups, process_overdue_followups, send_followup_reminder


def make_client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    db = SessionLocal()
    admin = User(id="admin-1", name="Admin", email="admin@example.local", password_hash=hash_password("password"), role=UserRole.admin)
    manager = User(id="manager-1", name="Manager", email="manager@example.local", password_hash=hash_password("password"), role=UserRole.manager)
    other_manager = User(id="manager-2", name="Other Manager", email="other@example.local", password_hash=hash_password("password"), role=UserRole.manager)
    viewer = User(id="viewer-1", name="Viewer", email="viewer@example.local", password_hash=hash_password("password"), role=UserRole.viewer)
    client = Client(id="client-1", name="Buyer", phone="+77000000000", city="Астана", telegram_user_id="42", telegram_chat_id="42", telegram_username="buyer")
    lead = Lead(id="lead-1", client_id=client.id, status=LeadStatus.new, source="telegram", ai_score=85, summary="Needs flour")
    state = ConversationState(client_id=client.id, matched_product_sku="snezhinka-25-1s", matched_product_name="Снежинка 25кг 1с", quantity_value=10, quantity_unit="мешок", city="Астана", phone="+77000000000")
    product = Product(id="product-1", sku="snezhinka-25-1s", name="Snezhinka 25kg 1s", price_kzt=5500, unit="bag", is_active=True)
    db.add_all([admin, manager, other_manager, viewer, client, lead, state, product])
    db.add(LeadEvent(lead_id=lead.id, event_type="created", note="Lead created from Telegram"))
    db.commit()
    db.close()

    app = create_app()

    def override_db():
      session = SessionLocal()
      try:
          yield session
      finally:
          session.close()

    app.dependency_overrides[get_db] = override_db
    test_client = TestClient(app)
    return test_client, SessionLocal


def auth_cookie(user_id: str, role: str) -> dict[str, str]:
    return {"session": create_session_token(user_id, role)}


def test_lead_list_search_and_detail_include_conversation_state() -> None:
    client, _ = make_client()

    response = client.get("/api/leads?q=snezhinka", cookies=auth_cookie("manager-1", "manager"))

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 1
    assert data[0]["conversation_state"]["matched_product_sku"] == "snezhinka-25-1s"
    assert data[0]["missing_fields"] == []

    detail = client.get("/api/leads/lead-1", cookies=auth_cookie("manager-1", "manager")).json()
    assert detail["suggested_next_action"]
    assert detail["conversation_state"]["matched_product_name"] == "Снежинка 25кг 1с"


def test_claim_status_note_follow_up_and_timeline() -> None:
    client, SessionLocal = make_client()

    claim = client.post("/api/leads/lead-1/claim", cookies=auth_cookie("manager-1", "manager"))
    assert claim.status_code == 200
    assert claim.json()["assigned_user_id"] == "manager-1"
    assert claim.json()["status"] == "in_progress"

    status = client.patch("/api/leads/lead-1", json={"status": "lost", "lost_reason": "No stock"}, cookies=auth_cookie("manager-1", "manager"))
    assert status.status_code == 200
    assert status.json()["lost_reason"] == "No stock"

    note = client.post("/api/leads/lead-1/notes", json={"text": "Called customer, waiting for quantity."}, cookies=auth_cookie("manager-1", "manager"))
    assert note.status_code == 200
    assert note.json()["text"].startswith("Called customer")

    due_at = (datetime.utcnow() + timedelta(days=1)).isoformat()
    follow = client.post("/api/leads/lead-1/follow-up", json={"due_at": due_at, "note": "Call tomorrow"}, cookies=auth_cookie("manager-1", "manager"))
    assert follow.status_code == 200
    assert follow.json()["follow_up_note"] == "Call tomorrow"

    complete = client.post("/api/leads/lead-1/follow-up/complete", cookies=auth_cookie("manager-1", "manager"))
    assert complete.status_code == 200
    assert complete.json()["follow_up_completed_at"] is not None

    events = client.get("/api/leads/lead-1/events", cookies=auth_cookie("manager-1", "manager")).json()
    event_types = {event["event_type"] for event in events}
    assert {"lead_claimed", "status_changed", "note_added", "follow_up_scheduled", "follow_up_completed"}.issubset(event_types)

    with SessionLocal() as db:
        assert db.query(LeadNote).count() == 1


def test_pipeline_status_update_permissions_and_handoff_block() -> None:
    client, _ = make_client()

    viewer = client.post("/api/leads/lead-1/status", json={"status": "in_progress"}, cookies=auth_cookie("viewer-1", "viewer"))
    assert viewer.status_code == 403

    unassigned = client.post("/api/leads/lead-1/status", json={"status": "in_progress"}, cookies=auth_cookie("manager-1", "manager"))
    assert unassigned.status_code == 403

    admin = client.post("/api/leads/lead-1/status", json={"status": "in_progress"}, cookies=auth_cookie("admin-1", "admin"))
    assert admin.status_code == 200

    client.post("/api/leads/lead-1/claim", cookies=auth_cookie("manager-1", "manager"))
    other_manager = client.post("/api/leads/lead-1/status", json={"status": "qualified"}, cookies=auth_cookie("manager-2", "manager"))
    assert other_manager.status_code == 403

    handoff = client.post("/api/leads/lead-1/status", json={"status": "handoff"}, cookies=auth_cookie("manager-1", "manager"))
    assert handoff.status_code == 400


def test_pipeline_lost_requires_reason_and_closing_cleans_active_fields() -> None:
    client, SessionLocal = make_client()
    client.post("/api/leads/lead-1/claim", cookies=auth_cookie("manager-1", "manager"))

    missing_reason = client.post("/api/leads/lead-1/status", json={"status": "lost"}, cookies=auth_cookie("manager-1", "manager"))
    assert missing_reason.status_code == 400

    with SessionLocal() as db:
        lead = db.get(Lead, "lead-1")
        lead.needs_manager = True
        lead.handoff_reason = "client_requested_manager"
        lead.handoff_at = datetime.utcnow()
        lead.next_follow_up_at = datetime.utcnow() + timedelta(days=1)
        lead.follow_up_note = "Call tomorrow"
        db.commit()

    lost = client.post("/api/leads/lead-1/status", json={"status": "lost", "lost_reason": "No budget"}, cookies=auth_cookie("manager-1", "manager"))
    assert lost.status_code == 200
    payload = lost.json()
    assert payload["status"] == "lost"
    assert payload["lost_reason"] == "No budget"
    assert payload["closed_at"] is not None
    assert payload["needs_manager"] is False
    assert payload["handoff_reason"] == "client_requested_manager"
    assert payload["handoff_resolved_at"] is not None
    assert payload["next_follow_up_at"] is None
    assert payload["follow_up_note"] is None
    assert payload["follow_up_completed_at"] is None

    with SessionLocal() as db:
        event = db.query(LeadEvent).filter(LeadEvent.event_type == "status_changed").order_by(LeadEvent.created_at.desc()).first()
        note = json.loads(event.note)
        assert note["from"] == "in_progress"
        assert note["to"] == "lost"
        assert note["lost_reason"] == "No budget"
        assert note["cleared_needs_manager"] is True
        assert note["cleared_follow_up"] is True


def test_pipeline_closed_and_reopen_timestamp_rules() -> None:
    client, _ = make_client()
    client.post("/api/leads/lead-1/claim", cookies=auth_cookie("manager-1", "manager"))

    closed = client.post("/api/leads/lead-1/status", json={"status": "closed"}, cookies=auth_cookie("manager-1", "manager"))
    assert closed.status_code == 200
    assert closed.json()["closed_at"] is not None
    assert closed.json()["lost_reason"] is None

    reopened = client.post("/api/leads/lead-1/status", json={"status": "qualified"}, cookies=auth_cookie("manager-1", "manager"))
    assert reopened.status_code == 200
    assert reopened.json()["status"] == "qualified"
    assert reopened.json()["closed_at"] is None
    assert reopened.json()["lost_reason"] is None

    lost = client.post("/api/leads/lead-1/status", json={"status": "lost", "lost_reason": "No stock"}, cookies=auth_cookie("manager-1", "manager"))
    assert lost.status_code == 200
    assert lost.json()["lost_reason"] == "No stock"

    reopened_again = client.post("/api/leads/lead-1/status", json={"status": "in_progress"}, cookies=auth_cookie("manager-1", "manager"))
    assert reopened_again.status_code == 200
    assert reopened_again.json()["closed_at"] is None
    assert reopened_again.json()["lost_reason"] is None


def test_dashboard_summary_tasks_and_viewer_rbac() -> None:
    client, _ = make_client()

    forbidden = client.post("/api/leads/lead-1/claim", cookies=auth_cookie("viewer-1", "viewer"))
    assert forbidden.status_code == 403

    summary = client.get("/api/dashboard/summary", cookies=auth_cookie("manager-1", "manager"))
    assert summary.status_code == 200
    assert summary.json()["hot"] == 1
    assert summary.json()["unassigned"] == 1

    due_at = (datetime.utcnow() - timedelta(hours=1)).isoformat()
    client.post("/api/leads/lead-1/follow-up", json={"due_at": due_at, "note": "Overdue"}, cookies=auth_cookie("manager-1", "manager"))
    tasks = client.get("/api/tasks/follow-ups", cookies=auth_cookie("manager-1", "manager"))
    assert tasks.status_code == 200
    assert tasks.json()["overdue"][0]["id"] == "lead-1"


def test_manager_reply_success_saves_message_event_and_updates_contact(monkeypatch) -> None:
    client, SessionLocal = make_client()
    sent = []
    monkeypatch.setattr("app.api.dashboard.send_user_message", lambda chat_id, text: sent.append((chat_id, text)) or True)
    client.post("/api/leads/lead-1/claim", cookies=auth_cookie("manager-1", "manager"))

    response = client.post("/api/leads/lead-1/reply", json={"message": "Здравствуйте, уточните количество мешков."}, cookies=auth_cookie("manager-1", "manager"))

    assert response.status_code == 200
    payload = response.json()
    assert payload["message"]["text"] == "Здравствуйте, уточните количество мешков."
    assert payload["message"]["sender_type"] == "manager"
    assert payload["message"]["author_user_id"] == "manager-1"
    assert payload["message"]["author_name"] == "Manager"
    assert payload["lead"]["status"] == "in_progress"
    assert payload["lead"]["last_contacted_at"] is not None
    assert payload["lead"]["last_activity_at"] is not None
    assert sent == [("42", "Здравствуйте, уточните количество мешков.")]

    with SessionLocal() as db:
        message = db.query(Message).filter(Message.sender_type == "manager").one()
        assert message.author_user_id == "manager-1"
        event = db.query(LeadEvent).filter(LeadEvent.event_type == "manager_replied").one()
        assert event.user_id == "manager-1"


def test_manager_reply_validation_and_permissions(monkeypatch) -> None:
    client, _ = make_client()
    monkeypatch.setattr("app.api.dashboard.send_user_message", lambda chat_id, text: True)

    empty = client.post("/api/leads/lead-1/reply", json={"message": "   "}, cookies=auth_cookie("manager-1", "manager"))
    assert empty.status_code == 400

    viewer = client.post("/api/leads/lead-1/reply", json={"message": "test"}, cookies=auth_cookie("viewer-1", "viewer"))
    assert viewer.status_code == 403

    unclaimed = client.post("/api/leads/lead-1/reply", json={"message": "test"}, cookies=auth_cookie("manager-1", "manager"))
    assert unclaimed.status_code == 403

    client.post("/api/leads/lead-1/claim", cookies=auth_cookie("manager-1", "manager"))
    other_manager = client.post("/api/leads/lead-1/reply", json={"message": "test"}, cookies=auth_cookie("manager-2", "manager"))
    assert other_manager.status_code == 403

    admin = client.post("/api/leads/lead-1/reply", json={"message": "Admin reply"}, cookies=auth_cookie("admin-1", "admin"))
    assert admin.status_code == 200


def test_manager_reply_missing_chat_id_and_send_failure(monkeypatch) -> None:
    client, SessionLocal = make_client()
    client.post("/api/leads/lead-1/claim", cookies=auth_cookie("manager-1", "manager"))

    with SessionLocal() as db:
        lead = db.get(Lead, "lead-1")
        lead.client.telegram_chat_id = None
        db.commit()

    missing_chat = client.post("/api/leads/lead-1/reply", json={"message": "test"}, cookies=auth_cookie("manager-1", "manager"))
    assert missing_chat.status_code == 400

    with SessionLocal() as db:
        lead = db.get(Lead, "lead-1")
        lead.client.telegram_chat_id = "42"
        db.commit()

    monkeypatch.setattr("app.api.dashboard.send_user_message", lambda chat_id, text: False)
    failed = client.post("/api/leads/lead-1/reply", json={"message": "test failure"}, cookies=auth_cookie("manager-1", "manager"))
    assert failed.status_code == 502

    with SessionLocal() as db:
        assert db.query(Message).filter(Message.sender_type == "manager").count() == 0
        event = db.query(LeadEvent).filter(LeadEvent.event_type == "manager_reply_failed").one()
        assert event.user_id == "manager-1"


def create_draft_offer(test_client: TestClient) -> dict:
    test_client.post("/api/leads/lead-1/claim", cookies=auth_cookie("manager-1", "manager"))
    response = test_client.post(
        "/api/leads/lead-1/offers",
        json={"title": "Flour quote", "note": "Delivery terms to confirm"},
        cookies=auth_cookie("manager-1", "manager"),
    )
    assert response.status_code == 200
    return response.json()


def add_offer_item(test_client: TestClient, offer_id: str, **overrides) -> dict:
    payload = {"product_id": "product-1", "quantity": 10, "discount_amount": 500}
    payload.update(overrides)
    response = test_client.post(f"/api/offers/{offer_id}/items", json=payload, cookies=auth_cookie("manager-1", "manager"))
    assert response.status_code == 200
    return response.json()


def test_offer_create_update_permissions_and_draft_editing() -> None:
    client, _ = make_client()

    viewer = client.post("/api/leads/lead-1/offers", json={"title": "Quote"}, cookies=auth_cookie("viewer-1", "viewer"))
    assert viewer.status_code == 403

    unassigned = client.post("/api/leads/lead-1/offers", json={"title": "Quote"}, cookies=auth_cookie("manager-1", "manager"))
    assert unassigned.status_code == 403

    offer = create_draft_offer(client)
    assert offer["title"] == "Flour quote"
    assert offer["status"] == "draft"

    updated = client.patch(
        f"/api/offers/{offer['id']}",
        json={"title": "Updated quote", "note": "Updated note", "expires_at": "2026-06-30T12:00:00"},
        cookies=auth_cookie("manager-1", "manager"),
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Updated quote"
    assert updated.json()["expires_at"] is not None

    other_manager = client.get(f"/api/offers/{offer['id']}", cookies=auth_cookie("manager-2", "manager"))
    assert other_manager.status_code == 403

    admin = client.get(f"/api/offers/{offer['id']}", cookies=auth_cookie("admin-1", "admin"))
    assert admin.status_code == 200


def test_offer_items_recalculate_and_validate() -> None:
    client, _ = make_client()
    offer = create_draft_offer(client)

    invalid = client.post(
        f"/api/offers/{offer['id']}/items",
        json={"title": "Bad", "quantity": -1, "unit_price": 100, "discount_amount": 0},
        cookies=auth_cookie("manager-1", "manager"),
    )
    assert invalid.status_code == 400

    too_much_discount = client.post(
        f"/api/offers/{offer['id']}/items",
        json={"title": "Bad", "quantity": 1, "unit_price": 100, "discount_amount": 101},
        cookies=auth_cookie("manager-1", "manager"),
    )
    assert too_much_discount.status_code == 400

    with_item = add_offer_item(client, offer["id"])
    assert with_item["subtotal_amount"] == 55000
    assert with_item["discount_amount"] == 500
    assert with_item["total_amount"] == 54500
    item = with_item["items"][0]
    assert item["title"] == "Snezhinka 25kg 1s"
    assert item["sku"] == "snezhinka-25-1s"

    updated = client.patch(
        f"/api/offers/{offer['id']}/items/{item['id']}",
        json={"quantity": 2, "unit_price": 6000, "discount_amount": 1000},
        cookies=auth_cookie("manager-1", "manager"),
    )
    assert updated.status_code == 200
    assert updated.json()["subtotal_amount"] == 12000
    assert updated.json()["discount_amount"] == 1000
    assert updated.json()["total_amount"] == 11000

    deleted = client.delete(f"/api/offers/{offer['id']}/items/{item['id']}", cookies=auth_cookie("manager-1", "manager"))
    assert deleted.status_code == 200
    assert deleted.json()["total_amount"] == 0
    assert deleted.json()["items"] == []


def test_offer_preview_send_and_read_only_after_sent(monkeypatch) -> None:
    client, SessionLocal = make_client()
    sent = []
    monkeypatch.setattr("app.api.dashboard.send_user_message", lambda chat_id, text: sent.append((chat_id, text)) or True)
    offer = create_draft_offer(client)

    no_items = client.post(f"/api/offers/{offer['id']}/send", json={}, cookies=auth_cookie("manager-1", "manager"))
    assert no_items.status_code == 400

    offer = add_offer_item(client, offer["id"])
    preview = client.get(f"/api/offers/{offer['id']}/preview", cookies=auth_cookie("manager-1", "manager"))
    assert preview.status_code == 200
    assert "Flour quote" in preview.json()["text"]

    sent_response = client.post(f"/api/offers/{offer['id']}/send", json={}, cookies=auth_cookie("manager-1", "manager"))
    assert sent_response.status_code == 200
    assert sent_response.json()["status"] == "sent"
    assert sent_response.json()["sent_at"] is not None
    assert sent == [("42", preview.json()["text"])]

    edit_sent = client.patch(f"/api/offers/{offer['id']}", json={"title": "Nope"}, cookies=auth_cookie("manager-1", "manager"))
    assert edit_sent.status_code == 400
    item_id = sent_response.json()["items"][0]["id"]
    edit_item = client.patch(f"/api/offers/{offer['id']}/items/{item_id}", json={"quantity": 5}, cookies=auth_cookie("manager-1", "manager"))
    assert edit_item.status_code == 400

    with SessionLocal() as db:
        message = db.query(Message).filter(Message.sender_type == "manager", Message.text == preview.json()["text"]).one()
        assert message.author_user_id == "manager-1"
        event = db.query(LeadEvent).filter(LeadEvent.event_type == "offer_sent").one()
        assert event.user_id == "manager-1"


def test_offer_send_missing_chat_and_telegram_failure(monkeypatch) -> None:
    client, SessionLocal = make_client()
    offer = create_draft_offer(client)
    offer = add_offer_item(client, offer["id"])

    with SessionLocal() as db:
        lead = db.get(Lead, "lead-1")
        lead.client.telegram_chat_id = None
        db.commit()
    missing_chat = client.post(f"/api/offers/{offer['id']}/send", json={}, cookies=auth_cookie("manager-1", "manager"))
    assert missing_chat.status_code == 400

    with SessionLocal() as db:
        lead = db.get(Lead, "lead-1")
        lead.client.telegram_chat_id = "42"
        db.commit()
    monkeypatch.setattr("app.api.dashboard.send_user_message", lambda chat_id, text: False)
    failed = client.post(f"/api/offers/{offer['id']}/send", json={}, cookies=auth_cookie("manager-1", "manager"))
    assert failed.status_code == 502
    with SessionLocal() as db:
        assert db.get(Offer, offer["id"]).status.value == "draft"
        assert db.query(LeadEvent).filter(LeadEvent.event_type == "offer_send_failed").count() == 1


def test_offer_status_transitions_and_accept_closes_lead(monkeypatch) -> None:
    client, SessionLocal = make_client()
    monkeypatch.setattr("app.api.dashboard.send_user_message", lambda chat_id, text: True)
    offer = create_draft_offer(client)
    offer = add_offer_item(client, offer["id"])

    invalid = client.post(f"/api/offers/{offer['id']}/status", json={"status": "accepted"}, cookies=auth_cookie("manager-1", "manager"))
    assert invalid.status_code == 400

    sent = client.post(f"/api/offers/{offer['id']}/send", json={}, cookies=auth_cookie("manager-1", "manager")).json()
    accepted = client.post(f"/api/offers/{offer['id']}/status", json={"status": "accepted", "note": "Customer confirmed"}, cookies=auth_cookie("manager-1", "manager"))
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "accepted"
    assert accepted.json()["accepted_at"] is not None

    final_change = client.post(f"/api/offers/{offer['id']}/status", json={"status": "declined"}, cookies=auth_cookie("manager-1", "manager"))
    assert final_change.status_code == 400

    with SessionLocal() as db:
        lead = db.get(Lead, "lead-1")
        assert lead.status == LeadStatus.closed
        assert lead.closed_at is not None
        assert db.query(LeadEvent).filter(LeadEvent.event_type == "offer_accepted").count() == 1
        assert db.query(LeadEvent).filter(LeadEvent.event_type == "status_changed").count() >= 1

    offer2 = client.post("/api/leads/lead-1/offers", json={"title": "Second quote"}, cookies=auth_cookie("admin-1", "admin")).json()
    client.post(f"/api/offers/{offer2['id']}/items", json={"title": "Custom", "quantity": 1, "unit_price": 1000}, cookies=auth_cookie("admin-1", "admin"))
    client.post(f"/api/offers/{offer2['id']}/send", json={}, cookies=auth_cookie("admin-1", "admin"))
    declined = client.post(f"/api/offers/{offer2['id']}/status", json={"status": "declined"}, cookies=auth_cookie("admin-1", "admin"))
    assert declined.status_code == 200
    assert declined.json()["declined_at"] is not None

    offer3 = client.post("/api/leads/lead-1/offers", json={"title": "Third quote"}, cookies=auth_cookie("admin-1", "admin")).json()
    client.post(f"/api/offers/{offer3['id']}/items", json={"title": "Custom", "quantity": 1, "unit_price": 1000}, cookies=auth_cookie("admin-1", "admin"))
    client.post(f"/api/offers/{offer3['id']}/send", json={}, cookies=auth_cookie("admin-1", "admin"))
    expired = client.post(f"/api/offers/{offer3['id']}/status", json={"status": "expired"}, cookies=auth_cookie("admin-1", "admin"))
    assert expired.status_code == 200
    assert expired.json()["status"] == "expired"


def seed_analytics_data(SessionLocal) -> None:
    base = datetime(2026, 6, 7, 10, 0, 0)
    with SessionLocal() as db:
        lead1 = db.get(Lead, "lead-1")
        lead1.created_at = base
        lead1.assigned_user_id = "manager-1"
        c2 = Client(id="client-2", name="Second", telegram_chat_id="43")
        c3 = Client(id="client-3", name="Third", telegram_chat_id="44")
        c4 = Client(id="client-4", name="Fourth", telegram_chat_id="45")
        leads = [
            Lead(id="lead-q", client_id="client-2", assigned_user_id="manager-1", status=LeadStatus.qualified, source="telegram", created_at=base),
            Lead(id="lead-h", client_id="client-3", assigned_user_id="manager-1", status=LeadStatus.handoff, source="telegram", needs_manager=True, created_at=base + timedelta(hours=1)),
            Lead(id="lead-w", client_id="client-4", assigned_user_id="manager-2", status=LeadStatus.closed, source="whatsapp", created_at=base + timedelta(hours=2), closed_at=base + timedelta(hours=3)),
            Lead(id="lead-l", client_id="client-1", assigned_user_id="manager-1", status=LeadStatus.lost, source="telegram", created_at=base + timedelta(days=1)),
            Lead(id="lead-admin", client_id="client-1", assigned_user_id="admin-1", status=LeadStatus.closed, source="manual", created_at=base + timedelta(hours=4)),
        ]
        db.add_all([c2, c3, c4, *leads])
        db.add_all([
            Message(lead_id="lead-q", client_id="client-2", direction=MessageDirection.out, sender_type="manager", author_user_id="manager-1", text="reply", created_at=base + timedelta(hours=1)),
            Message(lead_id="lead-admin", client_id="client-1", direction=MessageDirection.out, sender_type="manager", author_user_id="admin-1", text="admin reply", created_at=base + timedelta(hours=1)),
        ])
        db.add_all([
            Offer(id="offer-created", lead_id="lead-q", created_by_user_id="manager-1", status=OfferStatus.draft, title="Created", subtotal_amount=0, discount_amount=0, total_amount=0, created_at=base),
            Offer(id="offer-sent", lead_id="lead-q", created_by_user_id="manager-1", status=OfferStatus.sent, title="Sent", subtotal_amount=1000, discount_amount=0, total_amount=1000, created_at=base, sent_at=base + timedelta(hours=1)),
            Offer(id="offer-accepted", lead_id="lead-q", created_by_user_id="manager-1", status=OfferStatus.accepted, title="Accepted", subtotal_amount=1000, discount_amount=0, total_amount=1000, created_at=base, sent_at=base + timedelta(hours=1), accepted_at=base + timedelta(hours=2)),
            Offer(id="offer-declined", lead_id="lead-w", created_by_user_id="manager-2", status=OfferStatus.declined, title="Declined", subtotal_amount=1000, discount_amount=0, total_amount=1000, created_at=base, sent_at=base + timedelta(hours=1), declined_at=base + timedelta(hours=2)),
            Offer(id="offer-expired", lead_id="lead-q", created_by_user_id="manager-1", status=OfferStatus.expired, title="Expired", subtotal_amount=1000, discount_amount=0, total_amount=1000, created_at=base, sent_at=base + timedelta(hours=1), updated_at=base + timedelta(hours=5)),
            Offer(id="offer-outside", lead_id="lead-q", created_by_user_id="manager-1", status=OfferStatus.sent, title="Outside", subtotal_amount=1000, discount_amount=0, total_amount=1000, created_at=base - timedelta(days=2), sent_at=base - timedelta(days=2)),
        ])
        db.commit()


def test_analytics_overview_funnel_sources_offers_and_date_filtering() -> None:
    client, SessionLocal = make_client()
    seed_analytics_data(SessionLocal)

    params = "?from_date=2026-06-07&to_date=2026-06-07"
    overview = client.get(f"/api/analytics/overview{params}", cookies=auth_cookie("admin-1", "admin"))
    assert overview.status_code == 200
    data = overview.json()
    assert data["total_leads"] == 5
    assert data["new_leads"] == 1
    assert data["qualified_leads"] == 1
    assert data["handoff_leads"] == 1
    assert data["won_leads"] == 2
    assert data["lost_leads"] == 0
    assert data["needs_manager_leads"] == 1
    assert data["offers_created"] == 5
    assert data["offers_sent"] == 4
    assert data["offers_accepted"] == 1
    assert data["offers_declined"] == 1
    assert data["conversion_rate"] == 40.0
    assert data["offer_acceptance_rate"] == 25.0

    funnel = client.get(f"/api/analytics/funnel{params}", cookies=auth_cookie("admin-1", "admin")).json()
    assert funnel == {"new": 1, "qualified": 1, "handoff": 1, "offer_sent": 4, "won": 2}

    sources = client.get(f"/api/analytics/sources{params}", cookies=auth_cookie("admin-1", "admin")).json()
    by_source = {row["source"]: row for row in sources}
    assert by_source["telegram"]["leads"] == 3
    assert by_source["telegram"]["won"] == 0
    assert by_source["whatsapp"]["won"] == 1
    assert by_source["manual"]["conversion_rate"] == 100.0

    offers = client.get(f"/api/analytics/offers{params}", cookies=auth_cookie("admin-1", "admin")).json()
    assert offers == {"created": 5, "sent": 4, "accepted": 1, "declined": 1, "expired": 1, "acceptance_rate": 25.0}

    exclusive = client.get("/api/analytics/overview?from_date=2026-06-07T00:00:00&to_date=2026-06-07T10:00:00", cookies=auth_cookie("admin-1", "admin")).json()
    assert exclusive["total_leads"] == 0
    includes_first_second = client.get("/api/analytics/overview?from_date=2026-06-07T00:00:00&to_date=2026-06-07T10:00:01", cookies=auth_cookie("admin-1", "admin")).json()
    assert includes_first_second["total_leads"] == 2


def test_analytics_manager_scope_and_viewer_forbidden() -> None:
    client, SessionLocal = make_client()
    seed_analytics_data(SessionLocal)
    params = "?from_date=2026-06-07&to_date=2026-06-07"

    viewer = client.get(f"/api/analytics/overview{params}", cookies=auth_cookie("viewer-1", "viewer"))
    assert viewer.status_code == 403

    manager_overview = client.get(f"/api/analytics/overview{params}", cookies=auth_cookie("manager-1", "manager")).json()
    assert manager_overview["total_leads"] == 3
    assert manager_overview["won_leads"] == 0
    assert manager_overview["handoff_leads"] == 1

    manager_rows = client.get(f"/api/analytics/managers{params}", cookies=auth_cookie("manager-1", "manager")).json()
    assert [row["user_id"] for row in manager_rows] == ["manager-1"]
    assert manager_rows[0]["leads"] == 3
    assert manager_rows[0]["manager_replies"] == 1
    assert manager_rows[0]["offers_sent"] == 3
    assert manager_rows[0]["offers_accepted"] == 1

    admin_rows = client.get(f"/api/analytics/managers{params}", cookies=auth_cookie("admin-1", "admin")).json()
    ids = {row["user_id"] for row in admin_rows}
    assert {"manager-1", "manager-2", "admin-1"}.issubset(ids)
    assert "viewer-1" not in ids


def seed_followup_leads(SessionLocal) -> None:
    now = datetime.utcnow()
    with SessionLocal() as db:
        manager = db.get(User, "manager-1")
        manager.telegram_chat_id = "manager-chat"
        db.add_all([
            Client(id="fu-client-1", name="Overdue Client", telegram_chat_id="100"),
            Client(id="fu-client-2", name="Closed Client", telegram_chat_id="101"),
            Client(id="fu-client-3", name="Lost Client", telegram_chat_id="102"),
            Client(id="fu-client-4", name="Completed Client", telegram_chat_id="103"),
            Client(id="fu-client-5", name="Unassigned Client", telegram_chat_id="104"),
            Client(id="fu-client-6", name="Other Manager Client", telegram_chat_id="105"),
        ])
        db.add_all([
            Lead(id="fu-overdue", client_id="fu-client-1", assigned_user_id="manager-1", status=LeadStatus.in_progress, source="telegram", next_follow_up_at=now - timedelta(hours=2), follow_up_note="Call buyer"),
            Lead(id="fu-closed", client_id="fu-client-2", assigned_user_id="manager-1", status=LeadStatus.closed, source="telegram", next_follow_up_at=now - timedelta(hours=2), follow_up_note="Closed"),
            Lead(id="fu-lost", client_id="fu-client-3", assigned_user_id="manager-1", status=LeadStatus.lost, source="telegram", next_follow_up_at=now - timedelta(hours=2), follow_up_note="Lost"),
            Lead(id="fu-completed", client_id="fu-client-4", assigned_user_id="manager-1", status=LeadStatus.in_progress, source="telegram", next_follow_up_at=now - timedelta(hours=2), follow_up_completed_at=now - timedelta(hours=1), follow_up_note="Done"),
            Lead(id="fu-unassigned", client_id="fu-client-5", status=LeadStatus.in_progress, source="telegram", next_follow_up_at=now - timedelta(minutes=30), follow_up_note="Unassigned"),
            Lead(id="fu-other", client_id="fu-client-6", assigned_user_id="manager-2", status=LeadStatus.in_progress, source="telegram", next_follow_up_at=now + timedelta(hours=2), follow_up_note="Future"),
        ])
        db.commit()


def test_followup_reminder_delivery_counters_duplicate_and_exclusions(monkeypatch) -> None:
    client, SessionLocal = make_client()
    seed_followup_leads(SessionLocal)
    direct = []
    group = []
    monkeypatch.setattr("app.services.followup_reminders.send_telegram_message", lambda chat_id, text: direct.append((chat_id, text)) or True)
    monkeypatch.setattr("app.services.followup_reminders.send_manager_notification", lambda text: group.append(text) or True)

    with SessionLocal() as db:
        result = process_overdue_followups(db)
        assert result == {"scanned": 2, "sent": 2, "errors": 0}
        lead = db.get(Lead, "fu-overdue")
        assert lead.follow_up_reminder_sent_at is not None
        assert lead.follow_up_reminder_count == 1
        assert lead.last_activity_at is None
        assert db.query(LeadEvent).filter(LeadEvent.lead_id == "fu-overdue", LeadEvent.event_type == "follow_up_reminder_sent").count() == 1
        assert db.get(Lead, "fu-closed").follow_up_reminder_count == 0
        assert db.get(Lead, "fu-lost").follow_up_reminder_count == 0
        assert db.get(Lead, "fu-completed").follow_up_reminder_count == 0
        duplicate = process_overdue_followups(db)
        assert duplicate == {"scanned": 0, "sent": 0, "errors": 0}

    assert direct and direct[0][0] == "manager-chat"
    assert "http://localhost:3000/leads/fu-overdue" in direct[0][1]
    assert group and "fu-unassigned" in group[0]


def test_followup_reminder_recheck_24h_resend_fallback_and_failure(monkeypatch) -> None:
    _, SessionLocal = make_client()
    seed_followup_leads(SessionLocal)

    with SessionLocal() as db:
        lead = db.get(Lead, "fu-overdue")
        lead.status = LeadStatus.closed
        assert send_followup_reminder(db, lead) is False

        lead.status = LeadStatus.in_progress
        lead.follow_up_reminder_sent_at = datetime.utcnow() - timedelta(hours=25)
        lead.follow_up_reminder_count = 1
        db.get(User, "manager-1").telegram_chat_id = None
        db.commit()

    group = []
    monkeypatch.setattr("app.services.followup_reminders.send_telegram_message", lambda chat_id, text: False)
    monkeypatch.setattr("app.services.followup_reminders.send_manager_notification", lambda text: group.append(text) or True)
    with SessionLocal() as db:
        assert send_followup_reminder(db, db.get(Lead, "fu-overdue")) is True
        assert db.get(Lead, "fu-overdue").follow_up_reminder_count == 2
        assert group

    monkeypatch.setattr("app.services.followup_reminders.send_manager_notification", lambda text: False)
    with SessionLocal() as db:
        lead = db.get(Lead, "fu-unassigned")
        before = lead.follow_up_reminder_count or 0
        assert send_followup_reminder(db, lead) is False
        assert db.get(Lead, "fu-unassigned").follow_up_reminder_count == before


def test_followup_dashboard_metric_tasks_payload_and_scope() -> None:
    client, SessionLocal = make_client()
    seed_followup_leads(SessionLocal)

    summary = client.get("/api/dashboard/summary", cookies=auth_cookie("admin-1", "admin")).json()
    assert summary["overdue_followups"] == 2
    assert summary["overdue_follow_ups"] == 2

    tasks = client.get("/api/tasks/follow-ups", cookies=auth_cookie("admin-1", "admin")).json()
    assert [lead["id"] for lead in tasks["overdue"]] == ["fu-overdue", "fu-unassigned"]
    first = tasks["overdue"][0]
    assert first["is_overdue"] is True
    assert first["overdue_minutes"] >= 119
    assert tasks["today"][0]["id"] == "fu-other"

    manager_tasks = client.get("/api/tasks/follow-ups", cookies=auth_cookie("manager-1", "manager")).json()
    manager_ids = {lead["id"] for lead in manager_tasks["overdue"]}
    assert {"fu-overdue", "fu-unassigned"}.issubset(manager_ids)
    assert "fu-other" not in manager_ids

    with SessionLocal() as db:
        scoped = find_overdue_followups(db, {"role": "manager", "sub": "manager-1"})
        assert [lead.id for lead in scoped] == ["fu-overdue"]
