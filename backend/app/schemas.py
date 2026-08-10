from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator


class LoginRequest(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def validate_login_email(cls, value: str) -> str:
        email = value.strip().lower()
        if not email or "@" not in email:
            raise ValueError("value is not a valid email address")
        local_part, domain = email.rsplit("@", 1)
        if not local_part or "." not in domain or domain.startswith(".") or domain.endswith("."):
            raise ValueError("value is not a valid email address")
        return email


class UserOut(BaseModel):
    id: str
    name: str
    email: str
    role: str

    model_config = ConfigDict(from_attributes=True)


class ClientOut(BaseModel):
    id: str
    telegram_user_id: str | None = None
    telegram_chat_id: str | None = None
    telegram_username: str | None = None
    name: str | None = None
    phone: str | None = None
    company_name: str | None = None
    city: str | None = None
    client_type: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LeadOut(BaseModel):
    id: str
    client_id: str
    assigned_user_id: str | None = None
    status: str
    source: str
    intent: str | None = None
    city: str | None = None
    estimated_budget: float | None = None
    ai_score: int
    summary: str | None = None
    takeover_active: bool
    manager_notification_status: str | None = None
    priority: str | None = None
    next_follow_up_at: datetime | None = None
    follow_up_note: str | None = None
    follow_up_completed_at: datetime | None = None
    follow_up_reminder_sent_at: datetime | None = None
    follow_up_reminder_count: int = 0
    is_overdue: bool | None = None
    overdue_minutes: int | None = None
    last_activity_at: datetime | None = None
    last_contacted_at: datetime | None = None
    closed_at: datetime | None = None
    lost_reason: str | None = None
    needs_manager: bool = False
    handoff_reason: str | None = None
    handoff_at: datetime | None = None
    handoff_resolved_at: datetime | None = None
    ai_confidence: float | None = None
    created_at: datetime
    updated_at: datetime
    client: ClientOut | None = None

    model_config = ConfigDict(from_attributes=True)


class LeadPatch(BaseModel):
    status: str | None = None
    assigned_user_id: str | None = None
    note: str | None = None
    takeover_active: bool | None = None
    priority: str | None = None
    lost_reason: str | None = None


class LeadStatusUpdateRequest(BaseModel):
    status: str
    lost_reason: str | None = None


class ConversationStateOut(BaseModel):
    intent: str | None = None
    product_query: str | None = None
    matched_product_sku: str | None = None
    matched_product_name: str | None = None
    quantity_value: float | None = None
    quantity_unit: str | None = None
    pack_weight_kg: float | None = None
    budget_kzt: float | None = None
    city: str | None = None
    phone: str | None = None
    contact_via_telegram_only: bool = False
    summary: str | None = None
    confidence: float | None = None
    status: str | None = None

    model_config = ConfigDict(from_attributes=True)


class LeadDetailOut(LeadOut):
    conversation_state: ConversationStateOut | None = None
    suggested_next_action: str | None = None
    missing_fields: list[str] = []


class LeadEventOut(BaseModel):
    id: str
    lead_id: str
    user_id: str | None = None
    event_type: str
    note: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LeadNoteOut(BaseModel):
    id: str
    lead_id: str
    author_user_id: str | None = None
    text: str
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LeadNoteCreate(BaseModel):
    text: str


class FollowUpPatch(BaseModel):
    due_at: datetime
    note: str | None = None


class HandoffResolveRequest(BaseModel):
    note: str | None = None
    resume_ai: bool = False


class LeadReplyRequest(BaseModel):
    message: str


class MessageOut(BaseModel):
    id: str
    lead_id: str | None = None
    client_id: str | None = None
    direction: str
    text: str
    intent: str | None = None
    sender_type: str | None = None
    author_user_id: str | None = None
    author_name: str | None = None
    telegram_update_id: str | None = None
    telegram_message_id: str | None = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LeadReplyResponse(BaseModel):
    message: MessageOut
    lead: LeadDetailOut


class OfferItemOut(BaseModel):
    id: str
    offer_id: str
    product_id: str | None = None
    title: str
    sku: str | None = None
    quantity: float
    unit_price: float
    discount_amount: float
    total_amount: float
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OfferOut(BaseModel):
    id: str
    lead_id: str
    created_by_user_id: str | None = None
    status: str
    title: str
    currency: str = "KZT"
    subtotal_amount: float
    discount_amount: float
    total_amount: float
    note: str | None = None
    expires_at: datetime | None = None
    sent_at: datetime | None = None
    accepted_at: datetime | None = None
    declined_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    items: list[OfferItemOut] = []

    model_config = ConfigDict(from_attributes=True)


class OfferCreateRequest(BaseModel):
    title: str
    note: str | None = None
    expires_at: datetime | None = None


class OfferUpdateRequest(BaseModel):
    title: str | None = None
    note: str | None = None
    expires_at: datetime | None = None


class OfferItemCreateRequest(BaseModel):
    product_id: str | None = None
    title: str | None = None
    sku: str | None = None
    quantity: float
    unit_price: float | None = None
    discount_amount: float = 0


class OfferItemUpdateRequest(BaseModel):
    title: str | None = None
    sku: str | None = None
    quantity: float | None = None
    unit_price: float | None = None
    discount_amount: float | None = None


class OfferSendRequest(BaseModel):
    message: str | None = None


class OfferStatusUpdateRequest(BaseModel):
    status: str
    note: str | None = None


class OfferPreviewOut(BaseModel):
    text: str


class AnalyticsOverviewOut(BaseModel):
    total_leads: int
    new_leads: int
    qualified_leads: int
    handoff_leads: int
    in_progress_leads: int
    won_leads: int
    lost_leads: int
    needs_manager_leads: int
    offers_created: int
    offers_sent: int
    offers_accepted: int
    offers_declined: int
    conversion_rate: float
    offer_acceptance_rate: float


class AnalyticsFunnelOut(BaseModel):
    new: int
    qualified: int
    handoff: int
    offer_sent: int
    won: int


class ManagerAnalyticsOut(BaseModel):
    user_id: str
    name: str
    leads: int
    handoffs: int
    manager_replies: int
    offers_sent: int
    offers_accepted: int
    won: int
    lost: int
    conversion_rate: float


class SourceAnalyticsOut(BaseModel):
    source: str
    leads: int
    won: int
    lost: int
    conversion_rate: float


class OfferAnalyticsOut(BaseModel):
    created: int
    sent: int
    accepted: int
    declined: int
    expired: int
    acceptance_rate: float


class SettingOut(BaseModel):
    key: str
    value: str
    description: str | None = None

    model_config = ConfigDict(from_attributes=True)


class SettingPatch(BaseModel):
    value: str
    description: str | None = None


class HealthOut(BaseModel):
    status: str
    checks: dict[str, Any]
