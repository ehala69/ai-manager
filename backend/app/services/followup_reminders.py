import logging
from datetime import datetime, timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.db.models import Lead, LeadEvent, LeadStatus, User
from app.services.telegram import send_manager_notification, send_telegram_message

logger = logging.getLogger(__name__)
REMINDER_INTERVAL = timedelta(hours=24)


def find_overdue_followups(db: Session, user: dict | None = None) -> list[Lead]:
    now = datetime.utcnow()
    stmt = (
        select(Lead)
        .options(joinedload(Lead.client))
        .where(
            Lead.next_follow_up_at.is_not(None),
            Lead.next_follow_up_at <= now,
            Lead.follow_up_completed_at.is_(None),
            Lead.status.notin_([LeadStatus.closed, LeadStatus.lost]),
            or_(Lead.follow_up_reminder_sent_at.is_(None), Lead.follow_up_reminder_sent_at < now - REMINDER_INTERVAL),
        )
        .order_by(Lead.next_follow_up_at)
    )
    if user and user.get("role") == "manager":
        stmt = stmt.where(Lead.assigned_user_id == user["sub"])
    return list(db.scalars(stmt))


def is_reminder_eligible(lead: Lead, now: datetime | None = None) -> bool:
    now = now or datetime.utcnow()
    if not lead.next_follow_up_at or lead.follow_up_completed_at:
        return False
    if lead.status in {LeadStatus.closed, LeadStatus.lost}:
        return False
    if comparable_dt(lead.next_follow_up_at) > now:
        return False
    if lead.follow_up_reminder_sent_at and comparable_dt(lead.follow_up_reminder_sent_at) >= now - REMINDER_INTERVAL:
        return False
    return True


def comparable_dt(value: datetime) -> datetime:
    if value.tzinfo:
        return value.astimezone().replace(tzinfo=None)
    return value


def send_followup_reminder(db: Session, lead: Lead) -> bool:
    lead = db.scalar(select(Lead).options(joinedload(Lead.client)).where(Lead.id == lead.id))
    if not lead or not is_reminder_eligible(lead):
        return False
    text = format_followup_reminder(lead)
    delivered = False
    if lead.assigned_user_id:
        user = db.scalar(select(User).where(User.id == lead.assigned_user_id, User.is_active.is_(True)))
        if user and user.telegram_chat_id:
            delivered = send_telegram_message(user.telegram_chat_id, text)
    if not delivered:
        delivered = send_manager_notification(text)
    if not delivered:
        return False
    now = datetime.utcnow()
    lead.follow_up_reminder_sent_at = now
    lead.follow_up_reminder_count = (lead.follow_up_reminder_count or 0) + 1
    db.add(LeadEvent(lead_id=lead.id, user_id=lead.assigned_user_id, event_type="follow_up_reminder_sent", note=lead.follow_up_note))
    db.commit()
    return True


def process_overdue_followups(db: Session) -> dict[str, int]:
    leads = find_overdue_followups(db)
    result = {"scanned": len(leads), "sent": 0, "errors": 0}
    for lead in leads:
        try:
            if send_followup_reminder(db, lead):
                result["sent"] += 1
        except Exception as exc:
            db.rollback()
            result["errors"] += 1
            logger.exception("followup_reminder_failed lead_id=%s error=%s", lead.id, exc)
    return result


def format_followup_reminder(lead: Lead) -> str:
    settings = get_settings()
    client = lead.client
    customer = client.company_name or client.name or client.telegram_username or client.telegram_user_id or lead.id
    lines = [
        "Reminder: follow-up overdue",
        "",
        f"Lead: {customer}",
        f"Status: {lead.status.value if hasattr(lead.status, 'value') else lead.status}",
        f"Reason: {lead.follow_up_note or '-'}",
        f"Scheduled: {lead.next_follow_up_at.isoformat() if lead.next_follow_up_at else '-'}",
        "",
        "Open CRM and contact the client.",
    ]
    if settings.dashboard_public_url:
        lines.append(f"{settings.dashboard_public_url}/leads/{lead.id}")
    return "\n".join(lines)
