"""Current-state analytics for Phase 6.

These reports are mostly current-state metrics filtered by object timestamps, not
historical stage-duration analytics. Expired offer analytics temporarily use
Offer.updated_at until an explicit expired_at column is added.
"""

from datetime import datetime, time, timedelta

from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import Lead, LeadStatus, Message, Offer, OfferStatus, User, UserRole


def normalize_range(from_date: str | datetime | None, to_date: str | datetime | None) -> tuple[datetime | None, datetime | None]:
    return normalize_bound(from_date, is_to=False), normalize_bound(to_date, is_to=True)


def normalize_bound(value: str | datetime | None, is_to: bool) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    raw = str(value).strip()
    if not raw:
        return None
    if len(raw) == 10 and raw[4] == "-" and raw[7] == "-":
        parsed = datetime.fromisoformat(raw)
        return datetime.combine(parsed.date() + (timedelta(days=1) if is_to else timedelta()), time.min)
    return datetime.fromisoformat(raw.replace("Z", "+00:00"))


def rate(part: int, total: int) -> float:
    if not total:
        return 0.0
    return round(part / total * 100, 1)


def lead_scope(user: dict):
    if user["role"] == UserRole.admin.value:
        return []
    return [Lead.assigned_user_id == user["sub"]]


def apply_range(stmt, column, from_date: datetime | None, to_date: datetime | None):
    if from_date is not None:
        stmt = stmt.where(column >= from_date)
    if to_date is not None:
        stmt = stmt.where(column < to_date)
    return stmt


def lead_count(db: Session, user: dict, from_date: datetime | None, to_date: datetime | None, *criteria) -> int:
    stmt = select(func.count(Lead.id)).where(*lead_scope(user), *criteria)
    stmt = apply_range(stmt, Lead.created_at, from_date, to_date)
    return int(db.scalar(stmt) or 0)


def offer_count(db: Session, user: dict, from_date: datetime | None, to_date: datetime | None, column, *criteria) -> int:
    stmt = select(func.count(Offer.id)).join(Lead, Lead.id == Offer.lead_id).where(*lead_scope(user), *criteria, column.is_not(None))
    stmt = apply_range(stmt, column, from_date, to_date)
    return int(db.scalar(stmt) or 0)


def get_overview(db: Session, user: dict, from_date: datetime | None, to_date: datetime | None) -> dict:
    total = lead_count(db, user, from_date, to_date)
    won = lead_count(db, user, from_date, to_date, Lead.status == LeadStatus.closed)
    offers_sent = offer_count(db, user, from_date, to_date, Offer.sent_at)
    offers_accepted = offer_count(db, user, from_date, to_date, Offer.accepted_at)
    return {
        "total_leads": total,
        "new_leads": lead_count(db, user, from_date, to_date, Lead.status == LeadStatus.new),
        "qualified_leads": lead_count(db, user, from_date, to_date, Lead.status == LeadStatus.qualified),
        "handoff_leads": lead_count(db, user, from_date, to_date, Lead.status == LeadStatus.handoff),
        "in_progress_leads": lead_count(db, user, from_date, to_date, Lead.status == LeadStatus.in_progress),
        "won_leads": won,
        "lost_leads": lead_count(db, user, from_date, to_date, Lead.status == LeadStatus.lost),
        "needs_manager_leads": lead_count(db, user, from_date, to_date, Lead.needs_manager.is_(True)),
        "offers_created": offer_count(db, user, from_date, to_date, Offer.created_at),
        "offers_sent": offers_sent,
        "offers_accepted": offers_accepted,
        "offers_declined": offer_count(db, user, from_date, to_date, Offer.declined_at),
        "conversion_rate": rate(won, total),
        "offer_acceptance_rate": rate(offers_accepted, offers_sent),
    }


def get_pipeline_snapshot(db: Session, user: dict, from_date: datetime | None, to_date: datetime | None) -> dict:
    return {
        "new": lead_count(db, user, from_date, to_date, Lead.status == LeadStatus.new),
        "qualified": lead_count(db, user, from_date, to_date, Lead.status == LeadStatus.qualified),
        "handoff": lead_count(db, user, from_date, to_date, Lead.status == LeadStatus.handoff),
        "offer_sent": offer_count(db, user, from_date, to_date, Offer.sent_at),
        "won": lead_count(db, user, from_date, to_date, Lead.status == LeadStatus.closed),
    }


def get_offer_analytics(db: Session, user: dict, from_date: datetime | None, to_date: datetime | None) -> dict:
    sent = offer_count(db, user, from_date, to_date, Offer.sent_at)
    accepted = offer_count(db, user, from_date, to_date, Offer.accepted_at)
    expired_stmt = select(func.count(Offer.id)).join(Lead, Lead.id == Offer.lead_id).where(*lead_scope(user), Offer.status == OfferStatus.expired)
    expired_stmt = apply_range(expired_stmt, Offer.updated_at, from_date, to_date)
    expired = int(db.scalar(expired_stmt) or 0)
    return {
        "created": offer_count(db, user, from_date, to_date, Offer.created_at),
        "sent": sent,
        "accepted": accepted,
        "declined": offer_count(db, user, from_date, to_date, Offer.declined_at),
        "expired": expired,
        "acceptance_rate": rate(accepted, sent),
    }


def get_source_analytics(db: Session, user: dict, from_date: datetime | None, to_date: datetime | None) -> list[dict]:
    stmt = (
        select(
            Lead.source,
            func.count(Lead.id).label("leads"),
            func.sum(case((Lead.status == LeadStatus.closed, 1), else_=0)).label("won"),
            func.sum(case((Lead.status == LeadStatus.lost, 1), else_=0)).label("lost"),
        )
        .where(*lead_scope(user))
        .group_by(Lead.source)
        .order_by(Lead.source)
    )
    stmt = apply_range(stmt, Lead.created_at, from_date, to_date)
    rows = []
    for source, leads, won, lost in db.execute(stmt):
        lead_total = int(leads or 0)
        won_count = int(won or 0)
        rows.append({
            "source": source or "unknown",
            "leads": lead_total,
            "won": won_count,
            "lost": int(lost or 0),
            "conversion_rate": rate(won_count, lead_total),
        })
    return rows


def get_manager_analytics(db: Session, user: dict, from_date: datetime | None, to_date: datetime | None) -> list[dict]:
    users = db.scalars(select(User).where(User.is_active.is_(True), User.role.in_([UserRole.manager, UserRole.admin]))).all()
    if user["role"] != UserRole.admin.value:
        users = [row for row in users if row.id == user["sub"]]

    lead_rows = {
        row.user_id: row
        for row in db.execute(
            apply_range(
                select(
                    Lead.assigned_user_id.label("user_id"),
                    func.count(Lead.id).label("leads"),
                    func.sum(case((Lead.status == LeadStatus.handoff, 1), else_=0)).label("handoffs"),
                    func.sum(case((Lead.status == LeadStatus.closed, 1), else_=0)).label("won"),
                    func.sum(case((Lead.status == LeadStatus.lost, 1), else_=0)).label("lost"),
                )
                .where(Lead.assigned_user_id.is_not(None))
                .group_by(Lead.assigned_user_id),
                Lead.created_at,
                from_date,
                to_date,
            )
        )
    }
    reply_rows = {
        user_id: int(count or 0)
        for user_id, count in db.execute(
            apply_range(
                select(Message.author_user_id, func.count(Message.id))
                .where(Message.sender_type == "manager", Message.author_user_id.is_not(None))
                .group_by(Message.author_user_id),
                Message.created_at,
                from_date,
                to_date,
            )
        )
    }
    sent_rows = {
        user_id: int(count or 0)
        for user_id, count in db.execute(
            apply_range(
                select(Lead.assigned_user_id, func.count(Offer.id))
                .join(Lead, Lead.id == Offer.lead_id)
                .where(Lead.assigned_user_id.is_not(None), Offer.sent_at.is_not(None))
                .group_by(Lead.assigned_user_id),
                Offer.sent_at,
                from_date,
                to_date,
            )
        )
    }
    accepted_rows = {
        user_id: int(count or 0)
        for user_id, count in db.execute(
            apply_range(
                select(Lead.assigned_user_id, func.count(Offer.id))
                .join(Lead, Lead.id == Offer.lead_id)
                .where(Lead.assigned_user_id.is_not(None), Offer.accepted_at.is_not(None))
                .group_by(Lead.assigned_user_id),
                Offer.accepted_at,
                from_date,
                to_date,
            )
        )
    }

    result = []
    for row in users:
        lead_data = lead_rows.get(row.id)
        leads = int(getattr(lead_data, "leads", 0) or 0)
        handoffs = int(getattr(lead_data, "handoffs", 0) or 0)
        won = int(getattr(lead_data, "won", 0) or 0)
        lost = int(getattr(lead_data, "lost", 0) or 0)
        replies = reply_rows.get(row.id, 0)
        offers_sent = sent_rows.get(row.id, 0)
        offers_accepted = accepted_rows.get(row.id, 0)
        has_activity = any([leads, replies, offers_sent, offers_accepted])
        if row.role == UserRole.admin and not has_activity and user["role"] == UserRole.admin.value:
            continue
        result.append({
            "user_id": row.id,
            "name": row.name or row.email,
            "leads": leads,
            "handoffs": handoffs,
            "manager_replies": replies,
            "offers_sent": offers_sent,
            "offers_accepted": offers_accepted,
            "won": won,
            "lost": lost,
            "conversion_rate": rate(won, leads),
        })
    return sorted(result, key=lambda item: (-item["conversion_rate"], -item["won"], item["name"]))
