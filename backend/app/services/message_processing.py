"""Customer message routing for AI Manager V2."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.ai_manager.agent import AIManagerProviderError
from app.ai_manager.replies import build_v2_customer_reply
from app.ai_manager.runtime import build_ai_manager_v2_orchestrator
from app.db.models import Lead, LeadEvent, Message, MessageDirection
from app.services.escalation import request_handoff
from app.services.telegram import send_user_message
from app.core.config import get_settings

logger = logging.getLogger(__name__)

INTERNAL_HANDOFF_REASONS = {
    "invalid_ai_decision",
    "validation_failed",
    "tool_exception",
    "provider_error",
    "missing_provider_config",
}


def process_customer_message(db: Session, lead: Lead, inbound: Message) -> str:
    """Route one already-persisted inbound customer message through AI Manager V2."""
    settings = get_settings()
    if not settings.ai_manager_v2_enabled:
        return _skip_ai_disabled(db, lead)
    if settings.ai_manager_v2_shadow_mode:
        return _process_v2_shadow(db, lead, inbound)
    return _process_v2_enabled(db, lead, inbound)


def _process_v2_enabled(db: Session, lead: Lead, inbound: Message) -> str:
    """Run V2 in normal mode with a savepoint-protected failure boundary."""
    db.refresh(lead)
    if lead.takeover_active:
        _record_system_message(db, lead, "AI Manager V2 skipped: takeover active")
        db.commit()
        return "takeover"

    nested = db.begin_nested()
    try:
        result = asyncio.run(_run_v2_orchestrator(db, lead, inbound))
        if result.error and result.error != "validation_failed":
            raise AIManagerProviderError(result.error)
        reply = build_v2_customer_reply(result)
        nested.commit()
    except Exception as exc:
        _rollback_nested(nested)
        db.rollback()
        logger.warning("ai_manager_v2_failed lead_id=%s message_id=%s error=%s", lead.id, inbound.id, exc)
        _record_v2_technical_failure(db, lead, inbound, str(exc))
        db.commit()
        return "v2_failed"

    if _is_business_handoff(result.handoff_reason):
        request_handoff(
            db,
            lead,
            result.handoff_reason or "handoff_request",
            "handoff_requested",
            confidence=None,
            note=result.handoff_summary or result.handoff_reason,
            pause_ai=True,
        )

    if reply:
        outbound = Message(
            lead_id=lead.id,
            client_id=lead.client_id,
            direction=MessageDirection.out,
            sender_type="bot",
            text=reply,
            intent=lead.intent,
        )
        db.add(outbound)
        db.add(LeadEvent(lead_id=lead.id, event_type="message_out", note="AI Manager V2 automated reply"))
        db.commit()
        send_user_message(lead.client.telegram_chat_id, reply)
        return reply

    db.add(LeadEvent(lead_id=lead.id, event_type="ai_manager_v2_no_reply", note="V2 produced no customer reply"))
    db.commit()
    return "v2_no_reply"


def _process_v2_shadow(db: Session, lead: Lead, inbound: Message) -> str:
    """Run V2 as a dry run and roll back all V2 memory/tool writes."""
    db.refresh(lead)
    if lead.takeover_active:
        return "takeover"
    nested = db.begin_nested()
    try:
        asyncio.run(_run_v2_orchestrator(db, lead, inbound))
    except Exception as exc:
        logger.info("ai_manager_v2_shadow_failed lead_id=%s message_id=%s error=%s", lead.id, inbound.id, exc)
    finally:
        _rollback_nested(nested)
        db.rollback()
    return "shadow"


def _skip_ai_disabled(db: Session, lead: Lead) -> str:
    """Record that AI automation was intentionally skipped without customer-visible effects."""
    db.refresh(lead)
    _record_system_message(db, lead, "AI automation skipped: AI Manager V2 disabled")
    db.add(LeadEvent(lead_id=lead.id, event_type="ai_automation_skipped", note="AI Manager V2 disabled"))
    db.commit()
    return "ai_disabled"


async def _run_v2_orchestrator(db: Session, lead: Lead, inbound: Message):
    """Build and execute the V2 orchestrator without Telegram side effects."""
    orchestrator = build_ai_manager_v2_orchestrator(db)
    return await orchestrator.handle_message(
        lead_id=lead.id,
        client_id=lead.client_id,
        user_message=inbound.text,
        recent_messages=_recent_messages(db, lead.id, exclude_message_id=inbound.id),
        business_rules={
            "source_of_truth": "postgresql",
            "do_not_invent_terms": True,
            "telegram_group_id_is_manager_only": True,
        },
        channel="telegram",
        request_metadata={"message_id": inbound.id, "telegram_message_id": inbound.telegram_message_id},
    )


def _recent_messages(db: Session, lead_id: str, *, exclude_message_id: str, limit: int = 8) -> list[dict[str, Any]]:
    """Load a compact recent transcript for V2 prompt context."""
    rows = list(
        db.scalars(
            select(Message)
            .where(Message.lead_id == lead_id, Message.id != exclude_message_id)
            .order_by(desc(Message.created_at))
            .limit(limit)
        )
    )
    rows.reverse()
    return [{"sender_type": row.sender_type, "direction": row.direction.value, "text": row.text} for row in rows]


def _record_system_message(db: Session, lead: Lead, text: str) -> None:
    """Persist an internal system row that is never sent to Telegram."""
    db.add(Message(lead_id=lead.id, client_id=lead.client_id, direction=MessageDirection.system, sender_type="system", text=text))


def _record_v2_technical_failure(db: Session, lead: Lead, inbound: Message, error: str) -> None:
    """Record a technical V2 failure without notifying managers or customers."""
    _record_system_message(db, lead, f"AI Manager V2 failed before reply: {error[:500]}")
    db.add(LeadEvent(lead_id=lead.id, event_type="ai_manager_v2_failed", note=f"message_id={inbound.id} error={error[:500]}"))


def _rollback_nested(nested: Any) -> None:
    """Rollback a nested transaction if it is still active."""
    if getattr(nested, "is_active", False):
        nested.rollback()


def _is_business_handoff(reason: str | None) -> bool:
    """Return whether a V2 handoff reason should notify managers."""
    return bool(reason and reason not in INTERNAL_HANDOFF_REASONS and not reason.startswith("tool_exception"))
