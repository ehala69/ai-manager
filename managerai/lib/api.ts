export const API_BASE = process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000";

export async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...options,
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(options.headers || {}),
    },
  });
  if (!response.ok) {
    const text = await response.text();
    throw new Error(text || `Request failed: ${response.status}`);
  }
  return response.json() as Promise<T>;
}

export type Lead = {
  id: string;
  client_id: string;
  assigned_user_id?: string;
  status: string;
  source: string;
  intent?: string;
  city?: string;
  estimated_budget?: number;
  ai_score: number;
  summary?: string;
  takeover_active: boolean;
  manager_notification_status?: string;
  priority?: string;
  next_follow_up_at?: string;
  follow_up_note?: string;
  follow_up_completed_at?: string;
  follow_up_reminder_sent_at?: string;
  follow_up_reminder_count?: number;
  is_overdue?: boolean;
  overdue_minutes?: number;
  last_activity_at?: string;
  last_contacted_at?: string;
  closed_at?: string;
  lost_reason?: string;
  needs_manager: boolean;
  handoff_reason?: string;
  handoff_at?: string;
  handoff_resolved_at?: string;
  ai_confidence?: number;
  created_at: string;
  updated_at: string;
  client?: {
    id: string;
    name?: string;
    phone?: string;
    company_name?: string;
    city?: string;
    telegram_user_id?: string;
    telegram_username?: string;
  };
  conversation_state?: ConversationState | null;
  missing_fields?: string[];
  suggested_next_action?: string;
};

export type Message = {
  id: string;
  lead_id?: string;
  client_id?: string;
  direction: string;
  text: string;
  intent?: string;
  sender_type?: string;
  author_user_id?: string;
  author_name?: string;
  created_at: string;
};

export type LeadReplyResponse = {
  message: Message;
  lead: Lead;
};

export type Product = {
  id: string;
  sku: string;
  name: string;
  brand?: string;
  weight_kg?: number;
  grade?: string;
  price_kzt?: number;
  unit?: string;
  is_active: boolean;
  is_demo?: boolean;
};

export type OfferItem = {
  id: string;
  offer_id: string;
  product_id?: string;
  title: string;
  sku?: string;
  quantity: number;
  unit_price: number;
  discount_amount: number;
  total_amount: number;
  created_at: string;
};

export type Offer = {
  id: string;
  lead_id: string;
  created_by_user_id?: string;
  status: string;
  title: string;
  currency: string;
  subtotal_amount: number;
  discount_amount: number;
  total_amount: number;
  note?: string;
  expires_at?: string;
  sent_at?: string;
  accepted_at?: string;
  declined_at?: string;
  created_at: string;
  updated_at: string;
  items: OfferItem[];
};

export type ConversationState = {
  intent?: string;
  product_query?: string;
  matched_product_sku?: string;
  matched_product_name?: string;
  quantity_value?: number;
  quantity_unit?: string;
  pack_weight_kg?: number;
  budget_kzt?: number;
  city?: string;
  phone?: string;
  contact_via_telegram_only?: boolean;
  summary?: string;
  confidence?: number;
  status?: string;
};

export type LeadEvent = {
  id: string;
  lead_id: string;
  user_id?: string;
  event_type: string;
  note?: string;
  created_at: string;
};

export type LeadNote = {
  id: string;
  lead_id: string;
  author_user_id?: string;
  text: string;
  created_at: string;
  updated_at: string;
};

export type User = {
  id: string;
  name: string;
  email: string;
  role: string;
};

export type DashboardSummary = {
  new_today: number;
  unassigned: number;
  hot: number;
  needs_follow_up: number;
  overdue_follow_ups: number;
  overdue_followups?: number;
  in_progress: number;
  failed_notifications: number;
  needs_manager: number;
  unassigned_escalated: number;
};

export type AnalyticsOverview = {
  total_leads: number;
  new_leads: number;
  qualified_leads: number;
  handoff_leads: number;
  in_progress_leads: number;
  won_leads: number;
  lost_leads: number;
  needs_manager_leads: number;
  offers_created: number;
  offers_sent: number;
  offers_accepted: number;
  offers_declined: number;
  conversion_rate: number;
  offer_acceptance_rate: number;
};

export type AnalyticsFunnel = {
  new: number;
  qualified: number;
  handoff: number;
  offer_sent: number;
  won: number;
};

export type ManagerAnalytics = {
  user_id: string;
  name: string;
  leads: number;
  handoffs: number;
  manager_replies: number;
  offers_sent: number;
  offers_accepted: number;
  won: number;
  lost: number;
  conversion_rate: number;
};

export type SourceAnalytics = {
  source: string;
  leads: number;
  won: number;
  lost: number;
  conversion_rate: number;
};

export type OfferAnalytics = {
  created: number;
  sent: number;
  accepted: number;
  declined: number;
  expired: number;
  acceptance_rate: number;
};

export const STATUS_OPTIONS = ["new", "qualified", "handoff", "in_progress", "closed", "lost"];

export const MANUAL_STATUS_OPTIONS = ["new", "qualified", "in_progress", "closed", "lost"];

export const statusLabel = (status: string) =>
  ({
    new: "New",
    qualified: "Qualified",
    handoff: "Handoff",
    in_progress: "In progress",
    closed: "Won",
    lost: "Lost",
  }[status] || status);

export const formatDateTime = (value?: string) => (value ? new Date(value).toLocaleString() : "-");

export async function updateLeadStatus(id: string, status: string, lostReason?: string): Promise<Lead> {
  return apiFetch<Lead>(`/api/leads/${id}/status`, {
    method: "POST",
    body: JSON.stringify({ status, lost_reason: lostReason }),
  });
}

export async function getLeadOffers(leadId: string): Promise<Offer[]> {
  return apiFetch<Offer[]>(`/api/leads/${leadId}/offers`);
}

export async function createOffer(leadId: string, title: string): Promise<Offer> {
  return apiFetch<Offer>(`/api/leads/${leadId}/offers`, {
    method: "POST",
    body: JSON.stringify({ title }),
  });
}

export async function updateOffer(offerId: string, payload: Record<string, unknown>): Promise<Offer> {
  return apiFetch<Offer>(`/api/offers/${offerId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function addOfferItem(offerId: string, payload: Record<string, unknown>): Promise<Offer> {
  return apiFetch<Offer>(`/api/offers/${offerId}/items`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function updateOfferItem(offerId: string, itemId: string, payload: Record<string, unknown>): Promise<Offer> {
  return apiFetch<Offer>(`/api/offers/${offerId}/items/${itemId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
}

export async function deleteOfferItem(offerId: string, itemId: string): Promise<Offer> {
  return apiFetch<Offer>(`/api/offers/${offerId}/items/${itemId}`, { method: "DELETE" });
}

export async function previewOffer(offerId: string): Promise<{ text: string }> {
  return apiFetch<{ text: string }>(`/api/offers/${offerId}/preview`);
}

export async function sendOffer(offerId: string, message?: string): Promise<Offer> {
  return apiFetch<Offer>(`/api/offers/${offerId}/send`, {
    method: "POST",
    body: JSON.stringify({ message }),
  });
}

export async function updateOfferStatus(offerId: string, status: string, note?: string): Promise<Offer> {
  return apiFetch<Offer>(`/api/offers/${offerId}/status`, {
    method: "POST",
    body: JSON.stringify({ status, note }),
  });
}

export function analyticsParams(fromDate?: string, toDate?: string) {
  const params = new URLSearchParams();
  if (fromDate) params.set("from_date", fromDate);
  if (toDate) params.set("to_date", toDate);
  const query = params.toString();
  return query ? `?${query}` : "";
}

export async function getAnalyticsOverview(fromDate?: string, toDate?: string): Promise<AnalyticsOverview> {
  return apiFetch<AnalyticsOverview>(`/api/analytics/overview${analyticsParams(fromDate, toDate)}`);
}

export async function getAnalyticsFunnel(fromDate?: string, toDate?: string): Promise<AnalyticsFunnel> {
  return apiFetch<AnalyticsFunnel>(`/api/analytics/funnel${analyticsParams(fromDate, toDate)}`);
}

export async function getManagerAnalytics(fromDate?: string, toDate?: string): Promise<ManagerAnalytics[]> {
  return apiFetch<ManagerAnalytics[]>(`/api/analytics/managers${analyticsParams(fromDate, toDate)}`);
}

export async function getSourceAnalytics(fromDate?: string, toDate?: string): Promise<SourceAnalytics[]> {
  return apiFetch<SourceAnalytics[]>(`/api/analytics/sources${analyticsParams(fromDate, toDate)}`);
}

export async function getOfferAnalytics(fromDate?: string, toDate?: string): Promise<OfferAnalytics> {
  return apiFetch<OfferAnalytics>(`/api/analytics/offers${analyticsParams(fromDate, toDate)}`);
}
