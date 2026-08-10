from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.db.models import ConversationState, Lead, LeadEvent, LeadStatus, Message
from app.services.notifications import notify_manager_group

HOLDING_MESSAGE = "Я передам ваш вопрос менеджеру, он скоро ответит."

MANAGER_TERMS = ("менеджер", "оператор", "человек", "живой", "сотрудник", "консультант", "позвоните", "свяжитесь")
ANGER_TERMS = ("плохо", "ужас", "недоволен", "недовольна", "жалоба", "обман", "не устраивает", "злой", "злюсь")
NEGOTIATION_TERMS = (
    "скид",
    "дешевле",
    "уступ",
    "договор",
    "счет",
    "счёт",
    "накладн",
    "доставка за ваш",
    "условия",
    "отсроч",
    "оплата после",
    "контракт",
    "кп",
    "коммерческое",
)
READY_TERMS = ("заказать", "оформить", "беру", "куплю", "готов", "выставьте", "счет", "счёт")


@dataclass(frozen=True)
class EscalationDecision:
    triggered: bool
    reason: str | None = None
    event_type: str = "handoff_requested"
    note: str | None = None
    pause_ai: bool = True
    holding_message: str | None = HOLDING_MESSAGE


def evaluate_escalation(
    text: str,
    lead: Lead,
    state: ConversationState | None,
    search_result,
    ai_result: dict | None = None,
) -> EscalationDecision:
    normalized = text.lower().replace("ё", "е")
    confidence = float(getattr(search_result, "confidence", 0) or 0)
    reason = getattr(search_result, "reason", "")
    entities = getattr(search_result, "entities", None)
    intent = getattr(entities, "intent", None) or lead.intent
    if entities and (
        getattr(entities, "asks_price_question", False)
        or getattr(entities, "asks_order_summary", False)
        or getattr(entities, "asks_add_item", False)
        or (getattr(entities, "explicit_interest", False) and state and state.clarify_options_json and not state.matched_product_sku)
    ):
        return EscalationDecision(False)

    if any(term in normalized for term in MANAGER_TERMS):
        return EscalationDecision(True, "client_requested_manager", "client_requested_manager", "Client asked for manager")
    if any(term in normalized for term in ANGER_TERMS):
        return EscalationDecision(True, "client_dissatisfied", "handoff_requested", "Client appears dissatisfied")
    if any(term in normalized for term in NEGOTIATION_TERMS) and not getattr(entities, "asks_price_filter", False):
        return EscalationDecision(True, "commercial_negotiation", "handoff_requested", "Commercial terms need manager")
    if ai_result and ai_result.get("need_handoff"):
        return EscalationDecision(True, "ai_cannot_answer", "handoff_requested", "AI requested handoff")
    if ai_result and ai_result.get("ok") is False and reason == "not_catalog":
        return EscalationDecision(True, "ai_cannot_answer", "handoff_requested", "AI could not answer confidently")
    if (
        reason in {"unknown_product", "no_match", "empty_catalog"}
        and getattr(entities, "product_query", None)
        and not getattr(entities, "asks_availability", False)
        and not getattr(entities, "unknown_token", None)
    ):
        return EscalationDecision(True, "outside_known_context", "ai_low_confidence", "Outside known catalog context")
    if confidence < 0.60 and (intent in {"price", "stock", "order_request"} or getattr(entities, "explicit_interest", False)):
        return EscalationDecision(True, "ai_low_confidence", "ai_low_confidence", "Low confidence catalog match")
    if any(term in normalized for term in READY_TERMS) and state and is_ready_state(state):
        return EscalationDecision(True, "ready_to_buy", "handoff_requested", "Lead is ready to buy", holding_message=None)
    return EscalationDecision(False)


def request_handoff(
    db: Session,
    lead: Lead,
    reason: str,
    event_type: str,
    confidence: float | None = None,
    note: str | None = None,
    pause_ai: bool = True,
) -> bool:
    should_create_event = (not lead.needs_manager) or lead.handoff_reason != reason or lead.handoff_resolved_at is not None
    now = datetime.now(timezone.utc)
    lead.needs_manager = True
    lead.handoff_reason = reason
    lead.handoff_at = now
    lead.handoff_resolved_at = None
    lead.ai_confidence = Decimal(str(round(confidence, 3))) if confidence is not None else lead.ai_confidence
    lead.last_activity_at = now
    if pause_ai:
        lead.takeover_active = True
    if lead.status in {LeadStatus.new, LeadStatus.qualified}:
        lead.status = LeadStatus.handoff
    if not lead.next_follow_up_at or lead.follow_up_completed_at:
        lead.next_follow_up_at = now
        lead.follow_up_note = note or f"Handoff: {reason}"
        lead.follow_up_completed_at = None
    if should_create_event:
        db.add(LeadEvent(lead_id=lead.id, event_type=event_type, note=note or reason))
    db.flush()
    if should_create_event:
        notified = notify_manager_group(lead)
        lead.manager_notification_status = "sent" if notified else "failed"
        db.add(
            LeadEvent(
                lead_id=lead.id,
                event_type="manager_notified" if notified else "manager_notification_failed",
                note="Escalation notification sent" if notified else "Escalation notification failed",
            )
        )
    return should_create_event


def resolve_handoff(db: Session, lead: Lead, user_id: str, note: str | None = None, resume_ai: bool = False) -> Lead:
    lead.needs_manager = False
    lead.handoff_resolved_at = datetime.now(timezone.utc)
    lead.last_activity_at = lead.handoff_resolved_at
    if resume_ai:
        lead.takeover_active = False
    db.add(LeadEvent(lead_id=lead.id, user_id=user_id, event_type="handoff_resolved", note=note))
    db.flush()
    return lead


def scan_stale_ai_handoffs(db: Session, cutoff_minutes: int = 60) -> int:
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=cutoff_minutes)
    leads = list(
        db.scalars(
            select(Lead)
            .where(
                Lead.status.notin_([LeadStatus.closed, LeadStatus.lost]),
                Lead.takeover_active.is_(False),
                Lead.needs_manager.is_(False),
            )
            .limit(500)
        )
    )
    count = 0
    for lead in leads:
        latest = db.scalar(select(Message).where(Message.lead_id == lead.id).order_by(desc(Message.created_at)).limit(1))
        if not latest or latest.sender_type != "bot":
            continue
        created_at = latest.created_at
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        if created_at > cutoff:
            continue
        manager_after = db.scalar(
            select(Message)
            .where(Message.lead_id == lead.id, Message.sender_type == "manager", Message.created_at > latest.created_at)
            .order_by(desc(Message.created_at))
            .limit(1)
        )
        if manager_after or (lead.last_contacted_at and comparable_dt(lead.last_contacted_at) > comparable_dt(latest.created_at)):
            continue
        request_handoff(db, lead, "stale_after_ai_response", "handoff_requested", note="No manager response after AI reply")
        count += 1
    if count:
        db.commit()
    return count


def is_ready_state(state: ConversationState) -> bool:
    return bool(state.matched_product_sku and state.quantity_value)


def comparable_dt(value: datetime) -> datetime:
    if value.tzinfo:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value
