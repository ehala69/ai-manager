from datetime import datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.security import create_session_token, hash_password
from app.db.models import Base, Client, Lead, Message, MessageDirection, User, UserRole, LeadStatus
from app.db.session import get_db
from app.main import create_app
from app.services.escalation import scan_stale_ai_handoffs


def make_db():
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    return sessionmaker(bind=engine)()


def make_api_client():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine)
    with SessionLocal() as db:
        db.add_all(
            [
                User(id="admin-1", name="Admin", email="admin@example.local", password_hash=hash_password("password"), role=UserRole.admin),
                User(id="manager-1", name="Manager", email="manager@example.local", password_hash=hash_password("password"), role=UserRole.manager),
                User(id="manager-2", name="Other", email="other@example.local", password_hash=hash_password("password"), role=UserRole.manager),
                User(id="viewer-1", name="Viewer", email="viewer@example.local", password_hash=hash_password("password"), role=UserRole.viewer),
                Client(id="client-1", name="Buyer", telegram_user_id="42", telegram_chat_id="42"),
                Lead(id="lead-1", client_id="client-1", status=LeadStatus.handoff, source="telegram", assigned_user_id="manager-1", needs_manager=True, handoff_reason="client_requested_manager", handoff_at=datetime.utcnow(), takeover_active=True),
                Client(id="client-2", name="Unassigned", telegram_user_id="43", telegram_chat_id="43"),
                Lead(id="lead-2", client_id="client-2", status=LeadStatus.handoff, source="telegram", needs_manager=True, handoff_reason="client_dissatisfied", handoff_at=datetime.utcnow()),
            ]
        )
        db.commit()
    app = create_app()

    def override_db():
        session = SessionLocal()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_db
    return TestClient(app), SessionLocal


def auth_cookie(user_id: str, role: str) -> dict[str, str]:
    return {"session": create_session_token(user_id, role)}


def test_resolve_handoff_preserves_context_and_resume_ai_rules() -> None:
    client, SessionLocal = make_api_client()

    wrong = client.post("/api/leads/lead-1/handoff/resolve", json={}, cookies=auth_cookie("manager-2", "manager"))
    assert wrong.status_code == 403
    viewer = client.post("/api/leads/lead-1/handoff/resolve", json={}, cookies=auth_cookie("viewer-1", "viewer"))
    assert viewer.status_code == 403

    resolved = client.post("/api/leads/lead-1/handoff/resolve", json={"note": "Handled"}, cookies=auth_cookie("manager-1", "manager"))
    assert resolved.status_code == 200
    payload = resolved.json()
    assert payload["needs_manager"] is False
    assert payload["handoff_reason"] == "client_requested_manager"
    assert payload["handoff_at"] is not None
    assert payload["handoff_resolved_at"] is not None
    assert payload["takeover_active"] is True

    with SessionLocal() as db:
        lead = db.get(Lead, "lead-1")
        lead.needs_manager = True
        lead.takeover_active = True
        db.commit()

    resumed = client.post("/api/leads/lead-1/handoff/resolve", json={"resume_ai": True}, cookies=auth_cookie("admin-1", "admin"))
    assert resumed.status_code == 200
    assert resumed.json()["takeover_active"] is False


def test_escalation_filters_and_dashboard_summary() -> None:
    client, _ = make_api_client()

    needs = client.get("/api/leads?needs_manager=true", cookies=auth_cookie("manager-1", "manager"))
    assert needs.status_code == 200
    assert {lead["id"] for lead in needs.json()} == {"lead-1", "lead-2"}

    unassigned = client.get("/api/leads?unassigned_escalated=true", cookies=auth_cookie("manager-1", "manager"))
    assert unassigned.status_code == 200
    assert [lead["id"] for lead in unassigned.json()] == ["lead-2"]

    summary = client.get("/api/dashboard/summary", cookies=auth_cookie("manager-1", "manager"))
    assert summary.status_code == 200
    assert summary.json()["needs_manager"] == 2
    assert summary.json()["unassigned_escalated"] == 1


def test_stale_scan_escalates_only_eligible_bot_last_message(monkeypatch) -> None:
    db = make_db()
    monkeypatch.setattr("app.services.escalation.notify_manager_group", lambda lead: True)
    old = datetime.utcnow() - timedelta(minutes=90)
    client = Client(id="c1", telegram_user_id="1", telegram_chat_id="1")
    lead = Lead(id="l1", client_id="c1", status=LeadStatus.qualified, source="telegram")
    db.add_all([client, lead])
    db.add(Message(lead_id="l1", client_id="c1", direction=MessageDirection.out, sender_type="bot", text="bot", created_at=old))

    closed_client = Client(id="c2", telegram_user_id="2", telegram_chat_id="2")
    closed = Lead(id="l2", client_id="c2", status=LeadStatus.closed, source="telegram")
    db.add_all([closed_client, closed])
    db.add(Message(lead_id="l2", client_id="c2", direction=MessageDirection.out, sender_type="bot", text="bot", created_at=old))

    takeover_client = Client(id="c3", telegram_user_id="3", telegram_chat_id="3")
    takeover = Lead(id="l3", client_id="c3", status=LeadStatus.qualified, source="telegram", takeover_active=True)
    db.add_all([takeover_client, takeover])
    db.add(Message(lead_id="l3", client_id="c3", direction=MessageDirection.out, sender_type="bot", text="bot", created_at=old))

    replied_client = Client(id="c4", telegram_user_id="4", telegram_chat_id="4")
    replied = Lead(id="l4", client_id="c4", status=LeadStatus.qualified, source="telegram")
    db.add_all([replied_client, replied])
    db.add(Message(lead_id="l4", client_id="c4", direction=MessageDirection.out, sender_type="bot", text="bot", created_at=old))
    db.add(Message(lead_id="l4", client_id="c4", direction=MessageDirection.out, sender_type="manager", text="manager", created_at=datetime.utcnow()))
    db.commit()

    assert scan_stale_ai_handoffs(db, cutoff_minutes=60) == 1
    db.refresh(lead)
    db.refresh(closed)
    db.refresh(takeover)
    db.refresh(replied)
    assert lead.needs_manager is True
    assert lead.handoff_reason == "stale_after_ai_response"
    assert closed.needs_manager is False
    assert takeover.needs_manager is False
    assert replied.needs_manager is False
