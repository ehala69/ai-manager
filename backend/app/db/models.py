import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, Float, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


def uuid_str() -> str:
    return str(uuid.uuid4())


class UserRole(str, enum.Enum):
    admin = "admin"
    manager = "manager"
    viewer = "viewer"


class LeadStatus(str, enum.Enum):
    new = "new"
    qualified = "qualified"
    handoff = "handoff"
    in_progress = "in_progress"
    closed = "closed"
    lost = "lost"


class ConversationStatus(str, enum.Enum):
    idle = "idle"
    consult = "consult"
    collecting = "collecting"
    need_spec = "need_spec"
    need_qty = "need_qty"
    need_city = "need_city"
    need_phone = "need_phone"
    confirm = "confirm"
    handed_off = "handed_off"
    paused = "paused"


class MessageDirection(str, enum.Enum):
    in_ = "in"
    out = "out"
    system = "system"


class KnowledgeType(str, enum.Enum):
    faq = "faq"
    rule = "rule"
    delivery = "delivery"
    payment = "payment"
    script = "script"
    objection = "objection"
    promo = "promo"


class SyncJobType(str, enum.Enum):
    sheets_import = "sheets_import"
    sheets_export = "sheets_export"


class SyncJobStatus(str, enum.Enum):
    pending = "pending"
    running = "running"
    success = "success"
    failed = "failed"


class TelegramUpdateStatus(str, enum.Enum):
    processing = "processing"
    processed = "processed"
    failed = "failed"


class OfferStatus(str, enum.Enum):
    draft = "draft"
    sent = "sent"
    accepted = "accepted"
    declined = "declined"
    expired = "expired"


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(Enum(UserRole), nullable=False, default=UserRole.viewer)
    telegram_chat_id: Mapped[str | None] = mapped_column(String(64))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Client(Base, TimestampMixin):
    __tablename__ = "clients"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    telegram_user_id: Mapped[str | None] = mapped_column(String(64), index=True)
    telegram_chat_id: Mapped[str | None] = mapped_column(String(64), index=True)
    telegram_username: Mapped[str | None] = mapped_column(String(255))
    name: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(64))
    company_name: Mapped[str | None] = mapped_column(String(255))
    city: Mapped[str | None] = mapped_column(String(255))
    client_type: Mapped[str | None] = mapped_column(String(64))

    leads: Mapped[list["Lead"]] = relationship(back_populates="client")
    conversation_state: Mapped["ConversationState | None"] = relationship(back_populates="client")


class Lead(Base, TimestampMixin):
    __tablename__ = "leads"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.id"), index=True)
    assigned_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[LeadStatus] = mapped_column(Enum(LeadStatus), nullable=False, default=LeadStatus.new)
    source: Mapped[str] = mapped_column(String(64), nullable=False, default="telegram")
    intent: Mapped[str | None] = mapped_column(String(128))
    city: Mapped[str | None] = mapped_column(String(255))
    estimated_budget: Mapped[float | None] = mapped_column(Numeric(12, 2))
    ai_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    summary: Mapped[str | None] = mapped_column(Text)
    takeover_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    manager_notification_status: Mapped[str | None] = mapped_column(String(32))
    priority: Mapped[str | None] = mapped_column(String(32))
    next_follow_up_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    follow_up_note: Mapped[str | None] = mapped_column(Text)
    follow_up_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    follow_up_reminder_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    follow_up_reminder_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    last_activity_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_contacted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lost_reason: Mapped[str | None] = mapped_column(Text)
    needs_manager: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    handoff_reason: Mapped[str | None] = mapped_column(Text)
    handoff_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    handoff_resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ai_confidence: Mapped[float | None] = mapped_column(Numeric(5, 3))

    client: Mapped[Client] = relationship(back_populates="leads")
    messages: Mapped[list["Message"]] = relationship(back_populates="lead")


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    lead_id: Mapped[str | None] = mapped_column(ForeignKey("leads.id"), index=True)
    client_id: Mapped[str | None] = mapped_column(ForeignKey("clients.id"), index=True)
    direction: Mapped[MessageDirection] = mapped_column(Enum(MessageDirection), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    intent: Mapped[str | None] = mapped_column(String(128))
    sender_type: Mapped[str | None] = mapped_column(String(32))
    author_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    telegram_update_id: Mapped[str | None] = mapped_column(String(64))
    telegram_message_id: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    lead: Mapped[Lead | None] = relationship(back_populates="messages")

    __table_args__ = (
        Index("ix_messages_telegram_update_id", "telegram_update_id"),
        UniqueConstraint("telegram_update_id", name="uq_messages_telegram_update_id"),
    )


class Category(Base, TimestampMixin):
    __tablename__ = "categories"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    name: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("categories.id"))


class Product(Base, TimestampMixin):
    __tablename__ = "products"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    sku: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    slug: Mapped[str | None] = mapped_column(String(128), unique=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    category_id: Mapped[str | None] = mapped_column(ForeignKey("categories.id"))
    brand: Mapped[str | None] = mapped_column(String(128))
    weight_kg: Mapped[float | None] = mapped_column(Numeric(8, 2))
    grade: Mapped[str | None] = mapped_column(String(32))
    price_kzt: Mapped[float | None] = mapped_column(Numeric(12, 2))
    unit: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str | None] = mapped_column(Text)
    aliases: Mapped[str | None] = mapped_column(Text)
    search_text: Mapped[str | None] = mapped_column(Text)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Inventory(Base, TimestampMixin):
    __tablename__ = "inventory"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id"), index=True)
    warehouse: Mapped[str | None] = mapped_column(String(255))
    qty_available: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    lead_time_days: Mapped[int | None] = mapped_column(Integer)


class Price(Base):
    __tablename__ = "prices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    product_id: Mapped[str] = mapped_column(ForeignKey("products.id"), index=True)
    min_qty: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=1)
    price: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="KZT")
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Offer(Base, TimestampMixin):
    __tablename__ = "offers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    lead_id: Mapped[str] = mapped_column(ForeignKey("leads.id"), index=True, nullable=False)
    created_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[OfferStatus] = mapped_column(Enum(OfferStatus), nullable=False, default=OfferStatus.draft)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="KZT")
    subtotal_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    discount_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    total_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    note: Mapped[str | None] = mapped_column(Text)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    declined_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    lead: Mapped[Lead] = relationship()
    items: Mapped[list["OfferItem"]] = relationship(back_populates="offer", cascade="all, delete-orphan")


class OfferItem(Base):
    __tablename__ = "offer_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    offer_id: Mapped[str] = mapped_column(ForeignKey("offers.id"), index=True, nullable=False)
    product_id: Mapped[str | None] = mapped_column(ForeignKey("products.id"))
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    sku: Mapped[str | None] = mapped_column(String(128))
    quantity: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    unit_price: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False)
    discount_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    total_amount: Mapped[float] = mapped_column(Numeric(12, 2), nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    offer: Mapped[Offer] = relationship(back_populates="items")
    product: Mapped[Product | None] = relationship()


class KnowledgeBase(Base, TimestampMixin):
    __tablename__ = "knowledge_base"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    type: Mapped[KnowledgeType] = mapped_column(Enum(KnowledgeType), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class AiLog(Base):
    __tablename__ = "ai_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    lead_id: Mapped[str | None] = mapped_column(ForeignKey("leads.id"), index=True)
    model: Mapped[str] = mapped_column(String(255), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(64), nullable=False, default="v1")
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AiDecisionLog(Base):
    __tablename__ = "ai_decision_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    lead_id: Mapped[str | None] = mapped_column(ForeignKey("leads.id"), index=True)
    client_id: Mapped[str | None] = mapped_column(ForeignKey("clients.id"), index=True)
    message_id: Mapped[str | None] = mapped_column(ForeignKey("messages.id"), index=True)
    user_message: Mapped[str | None] = mapped_column(Text)
    stage_before: Mapped[str | None] = mapped_column(String(64))
    state_before_json: Mapped[str | None] = mapped_column(Text)
    decision_json: Mapped[str | None] = mapped_column(Text)
    tool_calls_json: Mapped[str | None] = mapped_column(Text)
    tool_results_json: Mapped[str | None] = mapped_column(Text)
    final_reply: Mapped[str | None] = mapped_column(Text)
    stage_after: Mapped[str | None] = mapped_column(String(64))
    state_after_json: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Float)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)


class SyncJob(Base):
    __tablename__ = "sync_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    type: Mapped[SyncJobType] = mapped_column(Enum(SyncJobType), nullable=False)
    status: Mapped[SyncJobStatus] = mapped_column(Enum(SyncJobStatus), nullable=False, default=SyncJobStatus.pending)
    error: Mapped[str | None] = mapped_column(Text)
    payload: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class LeadEvent(Base):
    __tablename__ = "lead_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    lead_id: Mapped[str] = mapped_column(ForeignKey("leads.id"), index=True)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    event_type: Mapped[str] = mapped_column(String(128), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class LeadNote(Base, TimestampMixin):
    __tablename__ = "lead_notes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    lead_id: Mapped[str] = mapped_column(ForeignKey("leads.id"), index=True, nullable=False)
    author_user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    text: Mapped[str] = mapped_column(Text, nullable=False)


class Setting(Base, TimestampMixin):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)


class ConversationState(Base, TimestampMixin):
    __tablename__ = "conversation_states"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    client_id: Mapped[str] = mapped_column(ForeignKey("clients.id"), unique=True, index=True)
    telegram_user_id: Mapped[str | None] = mapped_column(String(64), index=True)
    telegram_chat_id: Mapped[str | None] = mapped_column(String(64), index=True)
    intent: Mapped[str | None] = mapped_column(String(128))
    product_query: Mapped[str | None] = mapped_column(Text)
    matched_product_sku: Mapped[str | None] = mapped_column(String(128))
    matched_product_name: Mapped[str | None] = mapped_column(String(255))
    quantity_value: Mapped[float | None] = mapped_column(Numeric(12, 2))
    quantity_unit: Mapped[str | None] = mapped_column(String(64))
    pack_weight_kg: Mapped[float | None] = mapped_column(Numeric(8, 2))
    budget_kzt: Mapped[float | None] = mapped_column(Numeric(12, 2))
    city: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(64))
    contact_via_telegram_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    customer_name: Mapped[str | None] = mapped_column(String(255))
    language: Mapped[str | None] = mapped_column(String(16))
    summary: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[float | None] = mapped_column(Numeric(4, 3))
    status: Mapped[ConversationStatus] = mapped_column(Enum(ConversationStatus), nullable=False, default=ConversationStatus.idle)
    clarify_options_json: Mapped[str | None] = mapped_column(Text)
    last_clarification_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    v2_stage: Mapped[str | None] = mapped_column(String(64))
    v2_intent: Mapped[str | None] = mapped_column(String(128))
    selected_product_id: Mapped[str | None] = mapped_column(String(128))
    selected_product_name: Mapped[str | None] = mapped_column(String(255))
    selected_quantity: Mapped[str | None] = mapped_column(String(255))
    last_presented_options_json: Mapped[str | None] = mapped_column(Text)
    last_bot_question: Mapped[str | None] = mapped_column(Text)
    conversation_summary: Mapped[str | None] = mapped_column(Text)
    missing_fields_json: Mapped[str | None] = mapped_column(Text)
    order_draft_json: Mapped[str | None] = mapped_column(Text)
    last_tool_results_json: Mapped[str | None] = mapped_column(Text)
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    client: Mapped[Client] = relationship(back_populates="conversation_state")


class TelegramUpdate(Base):
    __tablename__ = "telegram_updates"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uuid_str)
    update_id: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    message_id: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[TelegramUpdateStatus] = mapped_column(Enum(TelegramUpdateStatus), nullable=False, default=TelegramUpdateStatus.processing)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
