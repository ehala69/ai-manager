from datetime import datetime

from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session

from app.db.models import Client, Lead, LeadEvent, LeadStatus, Message, MessageDirection, SyncJob, SyncJobStatus, SyncJobType
from app.services.lead_logic import calculate_ai_score, detect_intent, extract_city
from app.services.nlu import extract_entities


def get_or_create_client(
    db: Session,
    telegram_user_id: str | None,
    telegram_chat_id: str | None,
    name: str | None,
    chat_type: str | None = None,
    telegram_username: str | None = None,
) -> Client:
    if telegram_user_id:
        stmt = select(Client).where(Client.telegram_user_id == telegram_user_id)
    else:
        stmt = select(Client).where(Client.telegram_chat_id == telegram_chat_id)
    client = db.scalar(stmt)
    if client:
        if name and not client.name:
            client.name = name
        if telegram_username:
            client.telegram_username = telegram_username
        if chat_type == "private" and telegram_chat_id:
            client.telegram_chat_id = telegram_chat_id
        return client
    client = Client(telegram_user_id=telegram_user_id, telegram_chat_id=telegram_chat_id, name=name)
    client.telegram_username = telegram_username
    db.add(client)
    db.flush()
    return client


def get_or_create_open_lead(db: Session, client: Client) -> Lead:
    stmt = (
        select(Lead)
        .where(Lead.client_id == client.id, Lead.status.notin_([LeadStatus.closed, LeadStatus.lost]))
        .order_by(desc(Lead.created_at))
    )
    lead = db.scalar(stmt)
    if lead:
        return lead
    lead = Lead(client_id=client.id, source="telegram", status=LeadStatus.new, takeover_active=False, needs_manager=False)
    db.add(lead)
    db.flush()
    db.add(LeadEvent(lead_id=lead.id, event_type="created", note="Lead created from Telegram"))
    return lead


def save_inbound_message(db: Session, parsed: dict[str, str | None]) -> tuple[Lead, Message, bool]:
    existing = db.scalar(select(Message).where(Message.telegram_update_id == parsed["update_id"]))
    if existing:
        lead = db.get(Lead, existing.lead_id)
        return lead, existing, False  # type: ignore[return-value]
    client = get_or_create_client(
        db,
        parsed.get("telegram_user_id"),
        parsed.get("telegram_chat_id"),
        parsed.get("name"),
        parsed.get("chat_type"),
        parsed.get("telegram_username"),
    )
    lead = get_or_create_open_lead(db, client)
    text = parsed.get("text") or ""
    entities = extract_entities(text)
    intent = entities.intent if entities.intent != "unknown" else detect_intent(text)
    lead.intent = intent
    city = extract_city(text)
    if city:
        lead.city = city
        client.city = city
    if entities.budget_kzt:
        lead.estimated_budget = entities.budget_kzt
    if entities.phone:
        client.phone = entities.phone
    lead.last_activity_at = datetime.utcnow()
    lead.ai_score = calculate_ai_score(lead, has_phone=bool(client.phone))
    message = Message(
        lead_id=lead.id,
        client_id=client.id,
        direction=MessageDirection.in_,
        text=text,
        intent=intent,
        sender_type="client",
        telegram_update_id=parsed["update_id"],
        telegram_message_id=parsed.get("message_id"),
    )
    db.add(message)
    db.add(LeadEvent(lead_id=lead.id, event_type="message_in", note=f"Intent: {intent}"))
    db.commit()
    db.refresh(lead)
    db.refresh(message)
    return lead, message, True


def create_sync_export_job(db: Session, payload: str) -> SyncJob:
    job = SyncJob(type=SyncJobType.sheets_export, status=SyncJobStatus.pending, payload=payload)
    db.add(job)
    db.commit()
    db.refresh(job)
    return job
