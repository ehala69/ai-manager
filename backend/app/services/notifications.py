from app.core.config import get_settings
from app.db.models import Lead, LeadEvent, LeadStatus, User
from app.services.formatting import format_decimal
from app.services.telegram import send_manager_notification
from sqlalchemy import select
from sqlalchemy.orm import Session


def notify_manager_group(lead: Lead) -> bool:
    settings = get_settings()
    client = lead.client
    state = client.conversation_state
    username = f"@{client.telegram_username}" if client.telegram_username else "-"
    quantity = "-"
    if state and state.quantity_value:
        quantity = f"{format_decimal(state.quantity_value)} {state.quantity_unit or ''}".strip()
    contact = client.phone or ("Telegram only" if state and state.contact_via_telegram_only else "-")
    text = (
        "New lead\n"
        f"ID: {lead.id}\n"
        f"Client: {client.company_name or client.name or client.telegram_user_id or 'unknown'}\n"
        f"Telegram username: {username}\n"
        f"Telegram user ID: {client.telegram_user_id or '-'}\n"
        f"Selected product SKU: {(state.matched_product_sku if state else None) or '-'}\n"
        f"Product query: {(state.product_query if state else None) or '-'}\n"
        f"Matched product: {(state.matched_product_name if state else None) or '-'}\n"
        f"Quantity: {quantity}\n"
        f"City: {lead.city or client.city or '-'}\n"
        f"Phone/contact: {contact}\n"
        f"Intent: {lead.intent or '-'}\n"
        f"Budget: {lead.estimated_budget or '-'}\n"
        f"AI Score: {lead.ai_score}\n"
        f"Status: {lead.status.value}\n"
        f"Summary: {lead.summary or '-'}"
    )
    markup = {
        "inline_keyboard": [
            [
                {"text": "Open dashboard", "url": f"{settings.dashboard_public_url}/leads/{lead.id}"},
                {"text": "Take lead", "callback_data": f"lead_take:{lead.id}"},
            ]
        ]
    }
    return send_manager_notification(text, markup)


def handle_lead_take(db: Session, lead_id: str, telegram_user_id: str | None, manager_name: str | None) -> bool:
    lead = db.get(Lead, lead_id)
    if not lead:
        return send_manager_notification(f"Lead claim failed: lead {lead_id} not found.")

    user = None
    if telegram_user_id:
        user = db.scalar(select(User).where(User.telegram_chat_id == telegram_user_id, User.is_active.is_(True)))
    if user:
        lead.assigned_user_id = user.id
    lead.status = LeadStatus.in_progress
    note = f"Taken by {manager_name or telegram_user_id or 'unknown manager'}"
    if user:
        note += f" ({user.email})"
    db.add(LeadEvent(lead_id=lead.id, user_id=user.id if user else None, event_type="lead_taken", note=note))
    db.commit()
    return send_manager_notification(f"Lead {lead.id} is now in progress. {note}")
