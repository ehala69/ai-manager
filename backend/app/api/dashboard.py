import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import desc, func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload

from app.api.deps import admin_user, current_user, manager_user
from app.db.models import (
    AiLog,
    Client,
    ConversationState,
    Inventory,
    KnowledgeBase,
    Lead,
    LeadEvent,
    LeadNote,
    LeadStatus,
    Message,
    MessageDirection,
    Offer,
    OfferItem,
    OfferStatus,
    Price,
    Product,
    Setting,
    SyncJob,
    SyncJobStatus,
    SyncJobType,
    User,
    UserRole,
)
from app.db.session import get_db
from app.schemas import (
    AnalyticsFunnelOut,
    AnalyticsOverviewOut,
    ManagerAnalyticsOut,
    OfferAnalyticsOut,
    SourceAnalyticsOut,
    FollowUpPatch,
    HandoffResolveRequest,
    LeadDetailOut,
    LeadEventOut,
    LeadNoteCreate,
    LeadNoteOut,
    LeadOut,
    LeadPatch,
    LeadReplyRequest,
    LeadReplyResponse,
    LeadStatusUpdateRequest,
    MessageOut,
    OfferCreateRequest,
    OfferItemCreateRequest,
    OfferItemOut,
    OfferItemUpdateRequest,
    OfferOut,
    OfferPreviewOut,
    OfferSendRequest,
    OfferStatusUpdateRequest,
    OfferUpdateRequest,
    SettingOut,
    SettingPatch,
    UserOut,
)
from app.services.analytics import (
    get_manager_analytics,
    get_offer_analytics,
    get_overview,
    get_pipeline_snapshot,
    get_source_analytics,
    normalize_range,
)
from app.services.queue import queue_service
from app.services.escalation import resolve_handoff
from app.services.telegram import send_user_message

router = APIRouter(prefix="/api", tags=["dashboard"])


@router.get("/me", response_model=UserOut)
def me(payload: dict = Depends(current_user), db: Session = Depends(get_db)) -> User:
    user = db.get(User, payload["sub"])
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.get("/leads", response_model=list[LeadDetailOut])
def list_leads(
    status: str | None = None,
    city: str | None = None,
    assigned: str | None = None,
    mine: bool = False,
    unassigned: bool = False,
    needs_manager: bool = False,
    unassigned_escalated: bool = False,
    hot: bool = False,
    source: str | None = None,
    q: str | None = None,
    limit: int = 200,
    offset: int = 0,
    db: Session = Depends(get_db),
    user: dict = Depends(current_user),
) -> list[LeadDetailOut]:
    limit = max(1, min(limit, 500))
    stmt = select(Lead).options(joinedload(Lead.client)).outerjoin(Client).outerjoin(ConversationState, ConversationState.client_id == Lead.client_id)
    if status:
        stmt = stmt.where(Lead.status == LeadStatus(status))
    if city:
        stmt = stmt.where(or_(Lead.city.ilike(f"%{city}%"), Client.city.ilike(f"%{city}%"), ConversationState.city.ilike(f"%{city}%")))
    if assigned:
        stmt = stmt.where(Lead.assigned_user_id == assigned)
    if mine:
        stmt = stmt.where(Lead.assigned_user_id == user["sub"])
    if unassigned:
        stmt = stmt.where(Lead.assigned_user_id.is_(None))
    if needs_manager:
        stmt = stmt.where(Lead.needs_manager.is_(True))
    if unassigned_escalated:
        stmt = stmt.where(Lead.needs_manager.is_(True), Lead.assigned_user_id.is_(None))
    if hot:
        stmt = stmt.where(Lead.ai_score >= 80)
    if source:
        stmt = stmt.where(Lead.source == source)
    if q:
        pattern = f"%{q}%"
        stmt = stmt.where(
            or_(
                Lead.summary.ilike(pattern),
                Lead.intent.ilike(pattern),
                Lead.city.ilike(pattern),
                Client.name.ilike(pattern),
                Client.phone.ilike(pattern),
                Client.telegram_username.ilike(pattern),
                Client.telegram_user_id.ilike(pattern),
                ConversationState.product_query.ilike(pattern),
                ConversationState.matched_product_sku.ilike(pattern),
                ConversationState.matched_product_name.ilike(pattern),
            )
        )
    stmt = stmt.order_by(desc(func.coalesce(Lead.last_activity_at, Lead.updated_at, Lead.created_at))).limit(limit).offset(max(0, offset))
    return [build_lead_detail(db, lead) for lead in db.scalars(stmt)]


@router.get("/leads/{lead_id}", response_model=LeadDetailOut)
def get_lead(lead_id: str, db: Session = Depends(get_db), _: dict = Depends(current_user)) -> LeadDetailOut:
    lead = db.scalar(select(Lead).options(joinedload(Lead.client)).where(Lead.id == lead_id))
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    return build_lead_detail(db, lead)


@router.patch("/leads/{lead_id}", response_model=LeadOut)
def patch_lead(lead_id: str, payload: LeadPatch, db: Session = Depends(get_db), user: dict = Depends(manager_user)) -> Lead:
    lead = db.scalar(select(Lead).options(joinedload(Lead.client)).where(Lead.id == lead_id))
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    if payload.status:
        apply_status_transition(db, lead, payload.status, user, payload.lost_reason)
    if payload.assigned_user_id is not None:
        lead.assigned_user_id = payload.assigned_user_id
        db.add(LeadEvent(lead_id=lead.id, user_id=user["sub"], event_type="assigned", note=payload.assigned_user_id))
    if payload.takeover_active is not None:
        lead.takeover_active = payload.takeover_active
        db.add(LeadEvent(lead_id=lead.id, user_id=user["sub"], event_type="takeover", note=str(payload.takeover_active)))
    if payload.priority:
        lead.priority = payload.priority
        db.add(LeadEvent(lead_id=lead.id, user_id=user["sub"], event_type="priority_changed", note=payload.priority))
    if payload.note:
        db.add(LeadEvent(lead_id=lead.id, user_id=user["sub"], event_type="note", note=payload.note))
    lead.last_activity_at = utcnow()
    db.commit()
    db.refresh(lead)
    return lead


@router.post("/leads/{lead_id}/status", response_model=LeadDetailOut)
def update_lead_status(
    lead_id: str,
    payload: LeadStatusUpdateRequest,
    db: Session = Depends(get_db),
    user: dict = Depends(manager_user),
) -> LeadDetailOut:
    lead = db.scalar(select(Lead).options(joinedload(Lead.client)).where(Lead.id == lead_id))
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    if user["role"] != UserRole.admin.value and lead.assigned_user_id != user["sub"]:
        raise HTTPException(status_code=403, detail="Only assigned manager or admin can update status")
    apply_status_transition(db, lead, payload.status, user, payload.lost_reason)
    db.commit()
    db.refresh(lead)
    return build_lead_detail(db, lead)


@router.post("/leads/{lead_id}/claim", response_model=LeadOut)
def claim_lead(lead_id: str, db: Session = Depends(get_db), user: dict = Depends(manager_user)) -> Lead:
    lead = db.scalar(select(Lead).options(joinedload(Lead.client)).where(Lead.id == lead_id))
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    lead.assigned_user_id = user["sub"]
    if lead.status in {LeadStatus.new, LeadStatus.qualified, LeadStatus.handoff}:
        lead.status = LeadStatus.in_progress
        lead.last_contacted_at = utcnow()
    lead.last_activity_at = utcnow()
    db.add(LeadEvent(lead_id=lead.id, user_id=user["sub"], event_type="lead_claimed", note="Claimed from dashboard"))
    db.commit()
    db.refresh(lead)
    return lead


@router.post("/leads/{lead_id}/reply", response_model=LeadReplyResponse)
def reply_to_lead(
    lead_id: str,
    payload: LeadReplyRequest,
    db: Session = Depends(get_db),
    user: dict = Depends(manager_user),
) -> dict:
    text = payload.message.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Message is required")

    lead = db.scalar(select(Lead).options(joinedload(Lead.client)).where(Lead.id == lead_id))
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    if user["role"] != UserRole.admin.value and lead.assigned_user_id != user["sub"]:
        raise HTTPException(status_code=403, detail="Only assigned manager or admin can reply")
    if not lead.client.telegram_chat_id:
        raise HTTPException(status_code=400, detail="Client Telegram chat id is missing")

    now = utcnow()
    if not send_user_message(lead.client.telegram_chat_id, text):
        db.add(LeadEvent(lead_id=lead.id, user_id=user["sub"], event_type="manager_reply_failed", note=text[:500]))
        lead.last_activity_at = now
        db.commit()
        raise HTTPException(status_code=502, detail="Telegram message send failed")

    message = Message(
        lead_id=lead.id,
        client_id=lead.client_id,
        direction=MessageDirection.out,
        sender_type="manager",
        author_user_id=user["sub"],
        text=text,
        intent=lead.intent,
    )
    lead.last_contacted_at = now
    lead.last_activity_at = now
    if lead.status in {LeadStatus.new, LeadStatus.qualified, LeadStatus.handoff}:
        lead.status = LeadStatus.in_progress
    db.add(message)
    db.add(LeadEvent(lead_id=lead.id, user_id=user["sub"], event_type="manager_replied", note=text[:500]))
    db.commit()
    db.refresh(message)
    db.refresh(lead)
    return {"message": serialize_message(db, message), "lead": build_lead_detail(db, lead)}


@router.post("/leads/{lead_id}/handoff/resolve", response_model=LeadDetailOut)
def resolve_lead_handoff(
    lead_id: str,
    payload: HandoffResolveRequest,
    db: Session = Depends(get_db),
    user: dict = Depends(manager_user),
) -> LeadDetailOut:
    lead = db.scalar(select(Lead).options(joinedload(Lead.client)).where(Lead.id == lead_id))
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    if user["role"] != UserRole.admin.value and lead.assigned_user_id != user["sub"]:
        raise HTTPException(status_code=403, detail="Only assigned manager or admin can resolve handoff")
    resolve_handoff(db, lead, user["sub"], payload.note, payload.resume_ai)
    db.commit()
    db.refresh(lead)
    return build_lead_detail(db, lead)


@router.get("/leads/{lead_id}/events", response_model=list[LeadEventOut])
def list_lead_events(lead_id: str, db: Session = Depends(get_db), _: dict = Depends(current_user)) -> list[LeadEvent]:
    ensure_lead(db, lead_id)
    return list(db.scalars(select(LeadEvent).where(LeadEvent.lead_id == lead_id).order_by(LeadEvent.created_at)))


@router.get("/leads/{lead_id}/notes", response_model=list[LeadNoteOut])
def list_lead_notes(lead_id: str, db: Session = Depends(get_db), _: dict = Depends(current_user)) -> list[LeadNote]:
    ensure_lead(db, lead_id)
    return list(db.scalars(select(LeadNote).where(LeadNote.lead_id == lead_id).order_by(desc(LeadNote.created_at))))


@router.get("/leads/{lead_id}/offers", response_model=list[OfferOut])
def list_lead_offers(lead_id: str, db: Session = Depends(get_db), user: dict = Depends(manager_user)) -> list[Offer]:
    lead = get_offer_lead_for_user(db, lead_id, user)
    return list(db.scalars(select(Offer).options(selectinload(Offer.items)).where(Offer.lead_id == lead.id).order_by(desc(Offer.created_at))))


@router.post("/leads/{lead_id}/offers", response_model=OfferOut)
def create_offer(lead_id: str, payload: OfferCreateRequest, db: Session = Depends(get_db), user: dict = Depends(manager_user)) -> Offer:
    lead = get_offer_lead_for_user(db, lead_id, user)
    title = payload.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail="Offer title is required")
    offer = Offer(
        lead_id=lead.id,
        created_by_user_id=user["sub"],
        status=OfferStatus.draft,
        title=title,
        currency="KZT",
        subtotal_amount=0,
        discount_amount=0,
        total_amount=0,
        note=payload.note.strip() if payload.note else None,
        expires_at=payload.expires_at,
    )
    db.add(offer)
    db.add(LeadEvent(lead_id=lead.id, user_id=user["sub"], event_type="offer_created", note=title[:500]))
    lead.last_activity_at = utcnow()
    db.commit()
    db.refresh(offer)
    return load_offer(db, offer.id)


@router.get("/offers/{offer_id}", response_model=OfferOut)
def get_offer(offer_id: str, db: Session = Depends(get_db), user: dict = Depends(manager_user)) -> Offer:
    return get_offer_for_user(db, offer_id, user)


@router.patch("/offers/{offer_id}", response_model=OfferOut)
def update_offer(offer_id: str, payload: OfferUpdateRequest, db: Session = Depends(get_db), user: dict = Depends(manager_user)) -> Offer:
    offer = get_offer_for_user(db, offer_id, user)
    ensure_offer_draft(offer)
    if payload.title is not None:
        title = payload.title.strip()
        if not title:
            raise HTTPException(status_code=400, detail="Offer title is required")
        offer.title = title
    if "note" in payload.model_fields_set:
        offer.note = payload.note.strip() or None
    if "expires_at" in payload.model_fields_set:
        offer.expires_at = payload.expires_at
    offer.lead.last_activity_at = utcnow()
    db.commit()
    return load_offer(db, offer.id)


@router.post("/offers/{offer_id}/items", response_model=OfferOut)
def create_offer_item(offer_id: str, payload: OfferItemCreateRequest, db: Session = Depends(get_db), user: dict = Depends(manager_user)) -> Offer:
    offer = get_offer_for_user(db, offer_id, user)
    ensure_offer_draft(offer)
    product = db.get(Product, payload.product_id) if payload.product_id else None
    if payload.product_id and not product:
        raise HTTPException(status_code=404, detail="Product not found")
    title = (payload.title or (product.name if product else "")).strip()
    if not title:
        raise HTTPException(status_code=400, detail="Item title is required")
    unit_price = payload.unit_price if payload.unit_price is not None else (float(product.price_kzt or 0) if product else None)
    item = OfferItem(
        offer=offer,
        product_id=product.id if product else None,
        title=title,
        sku=(payload.sku or (product.sku if product else None)),
        quantity=payload.quantity,
        unit_price=unit_price if unit_price is not None else 0,
        discount_amount=payload.discount_amount,
    )
    validate_and_total_item(item)
    db.add(item)
    db.flush()
    recalculate_offer(offer)
    offer.lead.last_activity_at = utcnow()
    db.commit()
    return load_offer(db, offer.id)


@router.patch("/offers/{offer_id}/items/{item_id}", response_model=OfferOut)
def update_offer_item(offer_id: str, item_id: str, payload: OfferItemUpdateRequest, db: Session = Depends(get_db), user: dict = Depends(manager_user)) -> Offer:
    offer = get_offer_for_user(db, offer_id, user)
    ensure_offer_draft(offer)
    item = next((row for row in offer.items if row.id == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Offer item not found")
    if payload.title is not None:
        title = payload.title.strip()
        if not title:
            raise HTTPException(status_code=400, detail="Item title is required")
        item.title = title
    if payload.sku is not None:
        item.sku = payload.sku.strip() or None
    if payload.quantity is not None:
        item.quantity = payload.quantity
    if payload.unit_price is not None:
        item.unit_price = payload.unit_price
    if payload.discount_amount is not None:
        item.discount_amount = payload.discount_amount
    validate_and_total_item(item)
    recalculate_offer(offer)
    offer.lead.last_activity_at = utcnow()
    db.commit()
    return load_offer(db, offer.id)


@router.delete("/offers/{offer_id}/items/{item_id}", response_model=OfferOut)
def delete_offer_item(offer_id: str, item_id: str, db: Session = Depends(get_db), user: dict = Depends(manager_user)) -> Offer:
    offer = get_offer_for_user(db, offer_id, user)
    ensure_offer_draft(offer)
    item = next((row for row in offer.items if row.id == item_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Offer item not found")
    offer.items.remove(item)
    db.delete(item)
    db.flush()
    recalculate_offer(offer)
    offer.lead.last_activity_at = utcnow()
    db.commit()
    return load_offer(db, offer.id)


@router.get("/offers/{offer_id}/preview", response_model=OfferPreviewOut)
def preview_offer(offer_id: str, db: Session = Depends(get_db), user: dict = Depends(manager_user)) -> dict:
    offer = get_offer_for_user(db, offer_id, user)
    return {"text": format_offer_message(offer)}


@router.post("/offers/{offer_id}/send", response_model=OfferOut)
def send_offer(offer_id: str, payload: OfferSendRequest, db: Session = Depends(get_db), user: dict = Depends(manager_user)) -> Offer:
    offer = get_offer_for_user(db, offer_id, user)
    ensure_offer_draft(offer)
    if not offer.items:
        raise HTTPException(status_code=400, detail="Offer requires at least one item")
    if not offer.lead.client.telegram_chat_id:
        raise HTTPException(status_code=400, detail="Client Telegram chat id is missing")
    text = format_offer_message(offer, payload.message)
    now = utcnow()
    if not send_user_message(offer.lead.client.telegram_chat_id, text):
        db.add(LeadEvent(lead_id=offer.lead_id, user_id=user["sub"], event_type="offer_send_failed", note=offer.title[:500]))
        offer.lead.last_activity_at = now
        db.commit()
        raise HTTPException(status_code=502, detail="Telegram offer send failed")
    offer.status = OfferStatus.sent
    offer.sent_at = now
    offer.lead.last_contacted_at = now
    offer.lead.last_activity_at = now
    db.add(Message(lead_id=offer.lead_id, client_id=offer.lead.client_id, direction=MessageDirection.out, sender_type="manager", author_user_id=user["sub"], text=text, intent=offer.lead.intent))
    db.add(LeadEvent(lead_id=offer.lead_id, user_id=user["sub"], event_type="offer_sent", note=offer.title[:500]))
    db.commit()
    return load_offer(db, offer.id)


@router.post("/offers/{offer_id}/status", response_model=OfferOut)
def update_offer_status(offer_id: str, payload: OfferStatusUpdateRequest, db: Session = Depends(get_db), user: dict = Depends(manager_user)) -> Offer:
    offer = get_offer_for_user(db, offer_id, user)
    if offer.status != OfferStatus.sent:
        raise HTTPException(status_code=400, detail="Only sent offers can change status")
    try:
        next_status = OfferStatus(payload.status)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid offer status") from exc
    if next_status not in {OfferStatus.accepted, OfferStatus.declined, OfferStatus.expired}:
        raise HTTPException(status_code=400, detail="Invalid offer status transition")
    now = utcnow()
    offer.status = next_status
    note = payload.note or offer.title
    if next_status == OfferStatus.accepted:
        offer.accepted_at = now
        db.add(LeadEvent(lead_id=offer.lead_id, user_id=user["sub"], event_type="offer_accepted", note=note))
        apply_status_transition(db, offer.lead, LeadStatus.closed.value, user)
    elif next_status == OfferStatus.declined:
        offer.declined_at = now
        offer.lead.last_activity_at = now
        db.add(LeadEvent(lead_id=offer.lead_id, user_id=user["sub"], event_type="offer_declined", note=note))
    else:
        offer.lead.last_activity_at = now
        db.add(LeadEvent(lead_id=offer.lead_id, user_id=user["sub"], event_type="offer_expired", note=note))
    db.commit()
    return load_offer(db, offer.id)


@router.post("/leads/{lead_id}/notes", response_model=LeadNoteOut)
def create_lead_note(
    lead_id: str,
    payload: LeadNoteCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(manager_user),
) -> LeadNote:
    text = payload.text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Note text is required")
    lead = ensure_lead(db, lead_id)
    note = LeadNote(lead_id=lead.id, author_user_id=user["sub"], text=text)
    lead.last_activity_at = utcnow()
    db.add(note)
    db.add(LeadEvent(lead_id=lead.id, user_id=user["sub"], event_type="note_added", note=text[:500]))
    db.commit()
    db.refresh(note)
    return note


@router.post("/leads/{lead_id}/follow-up", response_model=LeadOut)
def schedule_follow_up(
    lead_id: str,
    payload: FollowUpPatch,
    db: Session = Depends(get_db),
    user: dict = Depends(manager_user),
) -> Lead:
    lead = db.scalar(select(Lead).options(joinedload(Lead.client)).where(Lead.id == lead_id))
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    lead.next_follow_up_at = payload.due_at
    lead.follow_up_note = payload.note
    lead.follow_up_completed_at = None
    lead.last_activity_at = utcnow()
    db.add(LeadEvent(lead_id=lead.id, user_id=user["sub"], event_type="follow_up_scheduled", note=payload.note))
    db.commit()
    db.refresh(lead)
    return lead


@router.post("/leads/{lead_id}/follow-up/complete", response_model=LeadOut)
def complete_follow_up(lead_id: str, db: Session = Depends(get_db), user: dict = Depends(manager_user)) -> Lead:
    lead = db.scalar(select(Lead).options(joinedload(Lead.client)).where(Lead.id == lead_id))
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    lead.follow_up_completed_at = utcnow()
    lead.last_activity_at = utcnow()
    db.add(LeadEvent(lead_id=lead.id, user_id=user["sub"], event_type="follow_up_completed", note=lead.follow_up_note))
    db.commit()
    db.refresh(lead)
    return lead


@router.get("/tasks/follow-ups")
def list_follow_ups(db: Session = Depends(get_db), user: dict = Depends(current_user)) -> dict:
    now = datetime.utcnow()
    today_end = now.replace(hour=23, minute=59, second=59, microsecond=999999)
    base = (
        select(Lead)
        .options(joinedload(Lead.client))
        .where(Lead.next_follow_up_at.is_not(None), Lead.status.notin_([LeadStatus.closed, LeadStatus.lost]))
        .order_by(Lead.next_follow_up_at)
    )
    if user["role"] == "manager":
        base = base.where(or_(Lead.assigned_user_id == user["sub"], Lead.assigned_user_id.is_(None)))
    leads = list(db.scalars(base))
    overdue = [lead for lead in leads if not lead.follow_up_completed_at and lead.next_follow_up_at and comparable_dt(lead.next_follow_up_at) <= now]
    today = [
        lead
        for lead in leads
        if not lead.follow_up_completed_at and lead.next_follow_up_at and now < comparable_dt(lead.next_follow_up_at) <= today_end
    ]
    upcoming = [lead for lead in leads if not lead.follow_up_completed_at and lead.next_follow_up_at and comparable_dt(lead.next_follow_up_at) > today_end]
    done = [lead for lead in leads if lead.follow_up_completed_at]
    return {
        "overdue": [lead_to_dict(lead, now) for lead in overdue],
        "today": [lead_to_dict(lead, now) for lead in today],
        "upcoming": [lead_to_dict(lead, now) for lead in upcoming],
        "done": [lead_to_dict(lead, now) for lead in done],
    }


@router.get("/analytics/overview", response_model=AnalyticsOverviewOut)
def analytics_overview(
    from_date: str | None = None,
    to_date: str | None = None,
    db: Session = Depends(get_db),
    user: dict = Depends(manager_user),
) -> dict:
    start, end = normalize_range(from_date, to_date)
    return get_overview(db, user, start, end)


@router.get("/analytics/funnel", response_model=AnalyticsFunnelOut)
def analytics_funnel(
    from_date: str | None = None,
    to_date: str | None = None,
    db: Session = Depends(get_db),
    user: dict = Depends(manager_user),
) -> dict:
    # Endpoint name kept for compatibility; values are a current pipeline snapshot.
    start, end = normalize_range(from_date, to_date)
    return get_pipeline_snapshot(db, user, start, end)


@router.get("/analytics/managers", response_model=list[ManagerAnalyticsOut])
def analytics_managers(
    from_date: str | None = None,
    to_date: str | None = None,
    db: Session = Depends(get_db),
    user: dict = Depends(manager_user),
) -> list[dict]:
    start, end = normalize_range(from_date, to_date)
    return get_manager_analytics(db, user, start, end)


@router.get("/analytics/sources", response_model=list[SourceAnalyticsOut])
def analytics_sources(
    from_date: str | None = None,
    to_date: str | None = None,
    db: Session = Depends(get_db),
    user: dict = Depends(manager_user),
) -> list[dict]:
    start, end = normalize_range(from_date, to_date)
    return get_source_analytics(db, user, start, end)


@router.get("/analytics/offers", response_model=OfferAnalyticsOut)
def analytics_offers(
    from_date: str | None = None,
    to_date: str | None = None,
    db: Session = Depends(get_db),
    user: dict = Depends(manager_user),
) -> dict:
    start, end = normalize_range(from_date, to_date)
    return get_offer_analytics(db, user, start, end)


@router.get("/dashboard/summary")
def dashboard_summary(db: Session = Depends(get_db), user: dict = Depends(current_user)) -> dict:
    now = datetime.utcnow()
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    lead_filter = []
    if user["role"] == "manager":
        lead_filter.append(or_(Lead.assigned_user_id == user["sub"], Lead.assigned_user_id.is_(None)))

    def count(*criteria) -> int:
        stmt = select(func.count(Lead.id)).where(*lead_filter, *criteria)
        return int(db.scalar(stmt) or 0)

    return {
        "new_today": count(Lead.created_at >= today_start),
        "unassigned": count(Lead.assigned_user_id.is_(None), Lead.status.notin_([LeadStatus.closed, LeadStatus.lost])),
        "hot": count(Lead.ai_score >= 80, Lead.status.notin_([LeadStatus.closed, LeadStatus.lost])),
        "needs_follow_up": count(Lead.next_follow_up_at.is_not(None), Lead.follow_up_completed_at.is_(None)),
        "overdue_follow_ups": count(Lead.next_follow_up_at <= now, Lead.follow_up_completed_at.is_(None), Lead.status.notin_([LeadStatus.closed, LeadStatus.lost])),
        "overdue_followups": count(Lead.next_follow_up_at <= now, Lead.follow_up_completed_at.is_(None), Lead.status.notin_([LeadStatus.closed, LeadStatus.lost])),
        "in_progress": count(Lead.status == LeadStatus.in_progress),
        "failed_notifications": count(Lead.manager_notification_status == "failed"),
        "needs_manager": count(Lead.needs_manager.is_(True)),
        "unassigned_escalated": count(Lead.needs_manager.is_(True), Lead.assigned_user_id.is_(None)),
    }


@router.get("/dashboard/activity")
def dashboard_activity(db: Session = Depends(get_db), _: dict = Depends(current_user), limit: int = 25) -> list[dict]:
    limit = max(1, min(limit, 100))
    rows = db.execute(
        select(LeadEvent, Lead, Client)
        .join(Lead, Lead.id == LeadEvent.lead_id)
        .join(Client, Client.id == Lead.client_id)
        .order_by(desc(LeadEvent.created_at))
        .limit(limit)
    ).all()
    return [
        {
            "id": event.id,
            "lead_id": lead.id,
            "event_type": event.event_type,
            "note": event.note,
            "created_at": event.created_at,
            "customer": client.company_name or client.name or client.telegram_username or client.telegram_user_id,
        }
        for event, lead, client in rows
    ]


@router.get("/users/managers", response_model=list[UserOut])
def list_managers(db: Session = Depends(get_db), _: dict = Depends(manager_user)) -> list[User]:
    return list(db.scalars(select(User).where(User.is_active.is_(True), User.role.in_([UserRole.admin, UserRole.manager])).order_by(User.email)))


@router.get("/clients")
def list_clients(db: Session = Depends(get_db), _: dict = Depends(current_user)) -> list[dict]:
    clients = db.scalars(select(Client).order_by(desc(Client.created_at)).limit(200))
    return [serialize_model(client) for client in clients]


@router.get("/clients/{client_id}")
def get_client(client_id: str, db: Session = Depends(get_db), _: dict = Depends(current_user)) -> dict:
    client = db.get(Client, client_id)
    if not client:
        raise HTTPException(status_code=404, detail="Client not found")
    return serialize_model(client)


@router.get("/messages")
def list_messages(lead_id: str | None = None, db: Session = Depends(get_db), _: dict = Depends(manager_user)) -> list[dict]:
    stmt = select(Message).order_by(desc(Message.created_at)).limit(500)
    if lead_id:
        stmt = stmt.where(Message.lead_id == lead_id)
    return [serialize_message(db, message) for message in db.scalars(stmt)]


@router.get("/ai-logs")
def list_ai_logs(db: Session = Depends(get_db), _: dict = Depends(admin_user)) -> list[dict]:
    return [serialize_model(log) for log in db.scalars(select(AiLog).order_by(desc(AiLog.created_at)).limit(200))]


@router.get("/catalog/products")
def list_products(db: Session = Depends(get_db), _: dict = Depends(current_user)) -> list[dict]:
    return [serialize_model(row) for row in db.scalars(select(Product).order_by(Product.name).limit(1000))]


@router.get("/catalog/inventory")
def list_inventory(db: Session = Depends(get_db), _: dict = Depends(current_user)) -> list[dict]:
    return [serialize_model(row) for row in db.scalars(select(Inventory).limit(1000))]


@router.get("/catalog/prices")
def list_prices(db: Session = Depends(get_db), _: dict = Depends(current_user)) -> list[dict]:
    return [serialize_model(row) for row in db.scalars(select(Price).limit(1000))]


@router.get("/knowledge")
def list_knowledge(db: Session = Depends(get_db), _: dict = Depends(current_user)) -> list[dict]:
    return [serialize_model(row) for row in db.scalars(select(KnowledgeBase).order_by(KnowledgeBase.type, KnowledgeBase.title))]


@router.post("/sync/sheets/import")
def request_sheets_import(db: Session = Depends(get_db), _: dict = Depends(admin_user)) -> dict:
    job = SyncJob(type=SyncJobType.sheets_import, status=SyncJobStatus.pending)
    db.add(job)
    db.commit()
    queue_service.enqueue("sheets_import", {"job_id": job.id})
    return {"job_id": job.id, "status": job.status.value}


@router.post("/sync/sheets/export")
def request_sheets_export(db: Session = Depends(get_db), _: dict = Depends(admin_user)) -> dict:
    job = SyncJob(type=SyncJobType.sheets_export, status=SyncJobStatus.pending)
    db.add(job)
    db.commit()
    queue_service.enqueue("sheets_export", {"job_id": job.id})
    return {"job_id": job.id, "status": job.status.value}


@router.get("/sync/jobs")
def list_sync_jobs(db: Session = Depends(get_db), _: dict = Depends(admin_user)) -> list[dict]:
    return [serialize_model(row) for row in db.scalars(select(SyncJob).order_by(desc(SyncJob.created_at)).limit(200))]


@router.get("/settings", response_model=list[SettingOut])
def list_settings(db: Session = Depends(get_db), _: dict = Depends(admin_user)) -> list[Setting]:
    return list(db.scalars(select(Setting).order_by(Setting.key)))


@router.patch("/settings/{key}", response_model=SettingOut)
def patch_setting(key: str, payload: SettingPatch, db: Session = Depends(get_db), _: dict = Depends(admin_user)) -> Setting:
    setting = db.get(Setting, key) or Setting(key=key, value=payload.value)
    setting.value = payload.value
    setting.description = payload.description
    db.add(setting)
    db.commit()
    db.refresh(setting)
    return setting


def get_offer_lead_for_user(db: Session, lead_id: str, user: dict) -> Lead:
    lead = db.scalar(select(Lead).options(joinedload(Lead.client)).where(Lead.id == lead_id))
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    if user["role"] != UserRole.admin.value and lead.assigned_user_id != user["sub"]:
        raise HTTPException(status_code=403, detail="Only assigned manager or admin can access offers")
    return lead


def get_offer_for_user(db: Session, offer_id: str, user: dict) -> Offer:
    offer = db.scalar(
        select(Offer)
        .options(selectinload(Offer.items), joinedload(Offer.lead).joinedload(Lead.client))
        .where(Offer.id == offer_id)
    )
    if not offer:
        raise HTTPException(status_code=404, detail="Offer not found")
    if user["role"] != UserRole.admin.value and offer.lead.assigned_user_id != user["sub"]:
        raise HTTPException(status_code=403, detail="Only assigned manager or admin can access offers")
    return offer


def load_offer(db: Session, offer_id: str) -> Offer:
    offer = db.scalar(select(Offer).options(selectinload(Offer.items), joinedload(Offer.lead).joinedload(Lead.client)).where(Offer.id == offer_id))
    if not offer:
        raise HTTPException(status_code=404, detail="Offer not found")
    return offer


def ensure_offer_draft(offer: Offer) -> None:
    if offer.status != OfferStatus.draft:
        raise HTTPException(status_code=400, detail="Only draft offers can be edited")


def money(value: float | int | Decimal | None) -> Decimal:
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def validate_and_total_item(item: OfferItem) -> None:
    quantity = money(item.quantity)
    unit_price = money(item.unit_price)
    discount = money(item.discount_amount)
    if quantity <= 0:
        raise HTTPException(status_code=400, detail="Quantity must be greater than zero")
    if unit_price < 0:
        raise HTTPException(status_code=400, detail="Unit price cannot be negative")
    if discount < 0:
        raise HTTPException(status_code=400, detail="Discount cannot be negative")
    gross = quantity * unit_price
    if discount > gross:
        raise HTTPException(status_code=400, detail="Discount cannot exceed item gross amount")
    item.quantity = quantity
    item.unit_price = unit_price
    item.discount_amount = discount
    item.total_amount = (gross - discount).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def recalculate_offer(offer: Offer) -> None:
    subtotal = Decimal("0.00")
    discount = Decimal("0.00")
    total = Decimal("0.00")
    for item in offer.items:
        quantity = money(item.quantity)
        unit_price = money(item.unit_price)
        item_discount = money(item.discount_amount)
        subtotal += quantity * unit_price
        discount += item_discount
        total += money(item.total_amount)
    offer.subtotal_amount = subtotal.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    offer.discount_amount = discount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    offer.total_amount = total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def format_amount(value: float | int | Decimal) -> str:
    amount = money(value)
    return f"{amount:,.0f}".replace(",", " ")


def format_offer_message(offer: Offer, custom_message: str | None = None) -> str:
    lines = []
    if custom_message and custom_message.strip():
        lines.extend([custom_message.strip(), ""])
    lines.append(f"Коммерческое предложение: {offer.title}")
    if offer.expires_at:
        lines.append(f"Действительно до: {offer.expires_at.strftime('%d.%m.%Y')}")
    lines.append("")
    for index, item in enumerate(offer.items, start=1):
        sku = f" ({item.sku})" if item.sku else ""
        lines.append(
            f"{index}. {item.title}{sku}: {format_amount(item.quantity)} x {format_amount(item.unit_price)} {offer.currency}"
            f" = {format_amount(item.total_amount)} {offer.currency}"
        )
        if money(item.discount_amount) > 0:
            lines.append(f"   Скидка: {format_amount(item.discount_amount)} {offer.currency}")
    lines.extend([
        "",
        f"Сумма: {format_amount(offer.subtotal_amount)} {offer.currency}",
        f"Скидка: {format_amount(offer.discount_amount)} {offer.currency}",
        f"Итого: {format_amount(offer.total_amount)} {offer.currency}",
    ])
    if offer.note:
        lines.extend(["", offer.note])
    return "\n".join(lines)


MANUAL_STATUS_VALUES = {
    LeadStatus.new.value,
    LeadStatus.qualified.value,
    LeadStatus.in_progress.value,
    LeadStatus.closed.value,
    LeadStatus.lost.value,
}


def apply_status_transition(db: Session, lead: Lead, status: str, user: dict, lost_reason: str | None = None) -> None:
    if status == LeadStatus.handoff.value:
        raise HTTPException(status_code=400, detail="Handoff status is controlled by escalation flow")
    if status not in MANUAL_STATUS_VALUES:
        raise HTTPException(status_code=400, detail="Invalid lead status")
    if user["role"] != UserRole.admin.value and lead.assigned_user_id != user["sub"]:
        raise HTTPException(status_code=403, detail="Only assigned manager or admin can update status")

    next_status = LeadStatus(status)
    reason = lost_reason.strip() if lost_reason else None
    if next_status == LeadStatus.lost and not reason:
        raise HTTPException(status_code=400, detail="Lost reason is required")

    previous = lead.status.value
    now = utcnow()
    cleared_needs_manager = False
    cleared_follow_up = False

    lead.status = next_status
    if next_status == LeadStatus.in_progress:
        lead.last_contacted_at = now
    if next_status in {LeadStatus.closed, LeadStatus.lost}:
        lead.closed_at = now
        if next_status == LeadStatus.lost:
            lead.lost_reason = reason
        else:
            lead.lost_reason = None
        if lead.needs_manager:
            cleared_needs_manager = True
            lead.needs_manager = False
            if not lead.handoff_resolved_at:
                lead.handoff_resolved_at = now
        if lead.next_follow_up_at or lead.follow_up_note or lead.follow_up_completed_at:
            cleared_follow_up = True
        lead.next_follow_up_at = None
        lead.follow_up_note = None
        lead.follow_up_completed_at = None
    else:
        lead.closed_at = None
        lead.lost_reason = None

    lead.last_activity_at = now
    event_payload = {
        "from": previous,
        "to": next_status.value,
        "cleared_needs_manager": cleared_needs_manager,
        "cleared_follow_up": cleared_follow_up,
    }
    if reason:
        event_payload["lost_reason"] = reason
    if lead.closed_at:
        event_payload["closed_at"] = lead.closed_at.isoformat()
    db.add(LeadEvent(lead_id=lead.id, user_id=user["sub"], event_type="status_changed", note=json.dumps(event_payload, ensure_ascii=False, separators=(",", ":"))))


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def comparable_dt(value: datetime) -> datetime:
    if value.tzinfo:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value


def ensure_lead(db: Session, lead_id: str) -> Lead:
    lead = db.get(Lead, lead_id)
    if not lead:
        raise HTTPException(status_code=404, detail="Lead not found")
    return lead


def build_lead_detail(db: Session, lead: Lead) -> LeadDetailOut:
    state = db.scalar(select(ConversationState).where(ConversationState.client_id == lead.client_id))
    data = LeadOut.model_validate(lead).model_dump()
    missing_fields: list[str] = []
    if state:
        if not state.matched_product_name and not state.product_query:
            missing_fields.append("product")
        if not state.quantity_value:
            missing_fields.append("quantity")
        if not (state.city or lead.city or lead.client.city):
            missing_fields.append("city")
        if not (state.phone or lead.client.phone or state.contact_via_telegram_only):
            missing_fields.append("phone")
        data["conversation_state"] = state
    else:
        data["conversation_state"] = None
        missing_fields = ["product", "quantity", "city", "phone"]
    data["missing_fields"] = missing_fields
    data["suggested_next_action"] = suggest_next_action(missing_fields, lead)
    return LeadDetailOut.model_validate(data)


def suggest_next_action(missing_fields: list[str], lead: Lead) -> str:
    if lead.status == LeadStatus.lost:
        return "Lead is lost. Review reason before reopening."
    if lead.status == LeadStatus.closed:
        return "Lead is won/closed. No immediate action needed."
    if lead.next_follow_up_at and not lead.follow_up_completed_at:
        return "Follow up with the customer."
    if "phone" in missing_fields:
        return "Ask for a phone number or confirm Telegram-only contact."
    if "quantity" in missing_fields:
        return "Ask how many bags/items the customer needs."
    if "city" in missing_fields:
        return "Ask for delivery city."
    if "product" in missing_fields:
        return "Clarify product, brand, weight, or grade."
    if not lead.assigned_user_id:
        return "Claim the lead and contact the customer."
    return "Contact the customer and move the deal to the next status."


def lead_to_dict(lead: Lead, now: datetime | None = None) -> dict:
    data = LeadOut.model_validate(lead).model_dump()
    now = now or datetime.utcnow()
    is_overdue = bool(
        lead.next_follow_up_at
        and not lead.follow_up_completed_at
        and lead.status not in {LeadStatus.closed, LeadStatus.lost}
        and comparable_dt(lead.next_follow_up_at) <= now
    )
    data["is_overdue"] = is_overdue
    data["overdue_minutes"] = int((now - comparable_dt(lead.next_follow_up_at)).total_seconds() // 60) if is_overdue and lead.next_follow_up_at else None
    return data


def serialize_model(row) -> dict:
    data = {}
    for column in row.__table__.columns:
        value = getattr(row, column.name)
        if hasattr(value, "value"):
            value = value.value
        data[column.name] = value
    return data


def serialize_message(db: Session, message: Message) -> dict:
    data = serialize_model(message)
    author_name = None
    if message.author_user_id:
        author = db.get(User, message.author_user_id)
        if author:
            author_name = author.name or author.email
    data["author_name"] = author_name
    return data
