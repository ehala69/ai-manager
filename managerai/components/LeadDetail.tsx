"use client";

import { FormEvent, useEffect, useState } from "react";
import { apiFetch, formatDateTime, Lead, LeadEvent, LeadNote, LeadReplyResponse, MANUAL_STATUS_OPTIONS, Message, statusLabel, updateLeadStatus, User } from "@/lib/api";
import { AIScoreBadge, customerName, handoffReasonLabel, productName, StatusBadge } from "./CRM";
import { EmptyState, ErrorState, LoadingState } from "./DataState";
import { OffersPanel } from "./OffersPanel";

export function LeadDetail({ id }: { id: string }) {
  const [lead, setLead] = useState<Lead | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [events, setEvents] = useState<LeadEvent[]>([]);
  const [notes, setNotes] = useState<LeadNote[]>([]);
  const [currentUser, setCurrentUser] = useState<User | null>(null);
  const [noteText, setNoteText] = useState("");
  const [replyText, setReplyText] = useState("");
  const [replyError, setReplyError] = useState("");
  const [handoffNote, setHandoffNote] = useState("");
  const [resumeAi, setResumeAi] = useState(false);
  const [followUpAt, setFollowUpAt] = useState("");
  const [followUpNote, setFollowUpNote] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState("");

  useEffect(() => {
    let cancelled = false;
    Promise.all([
        apiFetch<Lead>(`/api/leads/${id}`),
        apiFetch<Message[]>(`/api/messages?lead_id=${id}`),
        apiFetch<LeadEvent[]>(`/api/leads/${id}/events`),
        apiFetch<LeadNote[]>(`/api/leads/${id}/notes`),
        apiFetch<User>("/api/me"),
      ])
      .then(([leadData, messageData, eventData, noteData, userData]) => {
        if (cancelled) return;
      setLead(leadData);
      setMessages(messageData.reverse());
      setEvents(eventData);
      setNotes(noteData);
      setCurrentUser(userData);
      setFollowUpNote(leadData.follow_up_note || "");
      if (leadData.next_follow_up_at) setFollowUpAt(toInputDateTime(leadData.next_follow_up_at));
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load lead");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [id]);

  async function changeStatus(nextStatus: string, lostReason?: string) {
    const reason = nextStatus === "lost" ? (lostReason ?? window.prompt("Lost reason is required")?.trim()) : undefined;
    if (nextStatus === "lost" && !reason) return;
    setSubmitting("lead");
    try {
      const updated = await updateLeadStatus(id, nextStatus, reason);
      setLead(updated);
      await refreshEvents();
    } finally {
      setSubmitting("");
    }
  }

  async function claim() {
    setSubmitting("claim");
    try {
      const updated = await apiFetch<Lead>(`/api/leads/${id}/claim`, { method: "POST" });
      setLead(updated);
      await refreshEvents();
    } finally {
      setSubmitting("");
    }
  }

  async function addNote(event: FormEvent) {
    event.preventDefault();
    if (!noteText.trim()) return;
    setSubmitting("note");
    try {
      const note = await apiFetch<LeadNote>(`/api/leads/${id}/notes`, { method: "POST", body: JSON.stringify({ text: noteText }) });
      setNotes((current) => [note, ...current]);
      setNoteText("");
      await refreshEvents();
    } finally {
      setSubmitting("");
    }
  }

  async function scheduleFollowUp(event: FormEvent) {
    event.preventDefault();
    if (!followUpAt) return;
    setSubmitting("follow-up");
    try {
      const updated = await apiFetch<Lead>(`/api/leads/${id}/follow-up`, {
        method: "POST",
        body: JSON.stringify({ due_at: new Date(followUpAt).toISOString(), note: followUpNote }),
      });
      setLead(updated);
      await refreshEvents();
    } finally {
      setSubmitting("");
    }
  }

  async function completeFollowUp() {
    setSubmitting("follow-up");
    try {
      const updated = await apiFetch<Lead>(`/api/leads/${id}/follow-up/complete`, { method: "POST" });
      setLead(updated);
      await refreshEvents();
    } finally {
      setSubmitting("");
    }
  }

  async function sendReply(event: FormEvent) {
    event.preventDefault();
    const text = replyText.trim();
    if (!text || submitting) return;
    setSubmitting("reply");
    setReplyError("");
    try {
      const response = await apiFetch<LeadReplyResponse>(`/api/leads/${id}/reply`, {
        method: "POST",
        body: JSON.stringify({ message: text }),
      });
      setReplyText("");
      setLead(response.lead);
      setMessages((current) => [...current, response.message]);
      await refreshEvents();
    } catch (err) {
      setReplyError(err instanceof Error ? err.message : "Failed to send reply");
    } finally {
      setSubmitting("");
    }
  }

  async function resolveHandoff(event: FormEvent) {
    event.preventDefault();
    if (!lead || submitting) return;
    setSubmitting("handoff");
    try {
      const updated = await apiFetch<Lead>(`/api/leads/${id}/handoff/resolve`, {
        method: "POST",
        body: JSON.stringify({ note: handoffNote, resume_ai: resumeAi }),
      });
      setLead(updated);
      setHandoffNote("");
      setResumeAi(false);
      await refreshEvents();
    } finally {
      setSubmitting("");
    }
  }

  async function refreshEvents() {
    const eventData = await apiFetch<LeadEvent[]>(`/api/leads/${id}/events`);
    setEvents(eventData);
  }

  async function refreshLeadActivity() {
    const [leadData, messageData, eventData] = await Promise.all([
      apiFetch<Lead>(`/api/leads/${id}`),
      apiFetch<Message[]>(`/api/messages?lead_id=${id}`),
      apiFetch<LeadEvent[]>(`/api/leads/${id}/events`),
    ]);
    setLead(leadData);
    setMessages(messageData.reverse());
    setEvents(eventData);
  }

  if (loading) return <LoadingState />;
  if (error) return <ErrorState message={error} />;
  if (!lead) return <EmptyState message="Lead not found." />;

  const state = lead.conversation_state;
  const phone = lead.client?.phone || state?.phone;
  const canReply = Boolean(currentUser && (currentUser.role === "admin" || lead.assigned_user_id === currentUser.id));
  const replyDisabledReason = !currentUser
    ? "Sign in to reply."
    : !lead.assigned_user_id && currentUser.role !== "admin"
      ? "Claim this lead before replying."
      : lead.assigned_user_id !== currentUser.id && currentUser.role !== "admin"
        ? "Only the assigned manager or admin can reply."
        : "";
  const canResolveHandoff = Boolean(currentUser && lead.needs_manager && (currentUser.role === "admin" || lead.assigned_user_id === currentUser.id));
  const followUpOverdue = Boolean(
    lead.next_follow_up_at
    && !lead.follow_up_completed_at
    && !["closed", "lost"].includes(lead.status)
    && new Date(lead.next_follow_up_at) <= new Date()
  );

  return (
    <div className="space-y-5">
      <section className="sticky top-[73px] z-10 rounded-md border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-2xl font-semibold">{customerName(lead)}</h2>
              <StatusBadge status={lead.status} />
              <AIScoreBadge score={lead.ai_score} />
              {!lead.assigned_user_id && <span className="rounded bg-amber-50 px-2 py-1 text-xs font-medium text-amber-700">Unassigned</span>}
            </div>
            <p className="mt-1 text-sm text-slate-500">Created {formatDateTime(lead.created_at)} · Last activity {formatDateTime(lead.last_activity_at || lead.updated_at)}</p>
          </div>
          <div className="flex flex-wrap gap-2">
            {!lead.assigned_user_id && <button disabled={!!submitting} onClick={claim} className="rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white disabled:opacity-50">Claim</button>}
            <select disabled={!!submitting} className="rounded-md border border-slate-300 px-3 py-2 text-sm" value={lead.status} onChange={(event) => changeStatus(event.target.value)}>
              {lead.status === "handoff" && <option value="handoff" disabled>{statusLabel("handoff")}</option>}
              {MANUAL_STATUS_OPTIONS.map((status) => <option key={status} value={status}>{statusLabel(status)}</option>)}
            </select>
            <button disabled={!!submitting} onClick={() => changeStatus("closed")} className="rounded-md border border-slate-300 px-3 py-2 text-sm">Mark won</button>
            <button disabled={!!submitting} onClick={() => changeStatus("lost")} className="rounded-md border border-red-200 px-3 py-2 text-sm text-red-700">Mark lost</button>
          </div>
        </div>
      </section>

      {followUpOverdue && (
        <section className="rounded-md border border-amber-300 bg-amber-50 p-4">
          <div className="text-sm font-semibold text-amber-900">Follow-up overdue</div>
          <div className="mt-1 text-sm text-amber-800">Scheduled: {formatDateTime(lead.next_follow_up_at)}</div>
          <div className="mt-2 whitespace-pre-wrap text-sm text-slate-700">
            <span className="font-medium">Reason:</span> {lead.follow_up_note || "No follow-up note"}
          </div>
          <div className="mt-2 text-xs text-slate-600">
            Reminders sent: {lead.follow_up_reminder_count || 0}
            {lead.follow_up_reminder_sent_at ? ` / Last reminder: ${formatDateTime(lead.follow_up_reminder_sent_at)}` : ""}
          </div>
        </section>
      )}

      {(lead.needs_manager || lead.handoff_reason) && (
        <section className={`rounded-md border p-4 ${lead.needs_manager ? "border-amber-300 bg-amber-50" : "border-slate-200 bg-white"}`}>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <div className="text-sm font-semibold">{lead.needs_manager ? "Needs manager attention" : "Last handoff context"}</div>
              <div className="mt-1 text-sm text-slate-700">
                Reason: <span className="font-medium">{handoffReasonLabel(lead.handoff_reason)}</span>
                {lead.ai_confidence !== undefined && lead.ai_confidence !== null ? ` · Confidence: ${lead.ai_confidence}` : ""}
              </div>
              <div className="mt-1 text-xs text-slate-500">
                Handoff: {formatDateTime(lead.handoff_at)}{lead.handoff_resolved_at ? ` · Resolved: ${formatDateTime(lead.handoff_resolved_at)}` : ""}
              </div>
            </div>
            {lead.needs_manager && (
              <form onSubmit={resolveHandoff} className="w-full space-y-2 md:w-96">
                <input
                  className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
                  value={handoffNote}
                  onChange={(event) => setHandoffNote(event.target.value)}
                  placeholder="Resolution note"
                  disabled={!canResolveHandoff || submitting === "handoff"}
                />
                <label className="flex items-center gap-2 text-sm text-slate-700">
                  <input type="checkbox" checked={resumeAi} onChange={(event) => setResumeAi(event.target.checked)} disabled={!canResolveHandoff || submitting === "handoff"} />
                  Resume AI after resolving
                </label>
                {!canResolveHandoff && <div className="text-sm text-slate-600">{lead.assigned_user_id ? "Only assigned manager or admin can resolve." : "Claim this escalated lead before resolving."}</div>}
                <button disabled={!canResolveHandoff || submitting === "handoff"} className="rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white disabled:opacity-50">
                  {submitting === "handoff" ? "Resolving..." : "Mark as resolved"}
                </button>
              </form>
            )}
          </div>
        </section>
      )}

      <div className="grid gap-5 xl:grid-cols-[1fr_360px]">
        <main className="space-y-5">
          <Card title="AI Summary">
            <div className="grid gap-3 md:grid-cols-2">
              <Info label="What customer wants" value={lead.summary || state?.summary || state?.product_query || "Not provided"} />
              <Info label="Product" value={productName(lead)} />
              <Info label="SKU" value={state?.matched_product_sku} />
              <Info label="Quantity" value={state?.quantity_value ? `${state.quantity_value} ${state.quantity_unit || ""}` : undefined} />
              <Info label="City" value={lead.city || lead.client?.city || state?.city} />
              <Info label="Phone/contact" value={phone || (state?.contact_via_telegram_only ? "Telegram only" : undefined)} />
              <Info label="Budget" value={lead.estimated_budget ? `${lead.estimated_budget} KZT` : state?.budget_kzt ? `${state.budget_kzt} KZT` : undefined} />
              <Info label="Missing fields" value={lead.missing_fields?.length ? lead.missing_fields.join(", ") : "None"} />
            </div>
            <div className="mt-4 rounded-md bg-slate-100 p-3 text-sm">
              <span className="font-medium">Next action:</span> {lead.suggested_next_action || "Review and contact the customer."}
            </div>
          </Card>

          <Card title="Conversation">
            <div className="space-y-3">
              {messages.length ? messages.map((message) => <MessageBubble key={message.id} message={message} />) : <EmptyState message="No messages yet." />}
            </div>
            <form onSubmit={sendReply} className="mt-4 space-y-2 rounded-md border border-slate-200 bg-slate-50 p-3">
              <textarea
                className="min-h-24 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm disabled:bg-slate-100"
                value={replyText}
                onChange={(event) => setReplyText(event.target.value)}
                disabled={!canReply || submitting === "reply"}
                placeholder={canReply ? "Write a Telegram reply to the customer..." : replyDisabledReason}
              />
              {replyError && <div className="rounded bg-red-50 p-2 text-sm text-red-700">{replyError}</div>}
              {!canReply && <div className="text-sm text-slate-500">{replyDisabledReason}</div>}
              <div className="flex justify-end">
                <button
                  disabled={!canReply || !replyText.trim() || submitting === "reply"}
                  className="rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white disabled:opacity-50"
                >
                  {submitting === "reply" ? "Sending..." : "Send Telegram reply"}
                </button>
              </div>
            </form>
          </Card>

          <OffersPanel leadId={lead.id} onActivity={refreshLeadActivity} />

          <Card title="Timeline">
            <div className="space-y-3">
              {events.length ? events.map((event) => (
                <div key={event.id} className="border-l-2 border-slate-200 pl-3">
                  <div className="text-sm font-medium">{event.event_type.replaceAll("_", " ")}</div>
                  {event.note && <div className="text-sm text-slate-600">{event.note}</div>}
                  <div className="text-xs text-slate-500">{formatDateTime(event.created_at)}</div>
                </div>
              )) : <EmptyState message="No activity yet." />}
            </div>
          </Card>

          <Card title="Internal Notes">
            <form onSubmit={addNote} className="mb-4 space-y-2">
              <textarea className="min-h-24 w-full rounded-md border border-slate-300 px-3 py-2 text-sm" value={noteText} onChange={(event) => setNoteText(event.target.value)} placeholder="Add an internal note. This is not sent to the customer." />
              <button disabled={submitting === "note"} className="rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white disabled:opacity-50">Add note</button>
            </form>
            <div className="space-y-3">
              {notes.length ? notes.map((note) => (
                <div key={note.id} className="rounded-md bg-slate-100 p-3">
                  <p className="whitespace-pre-wrap text-sm">{note.text}</p>
                  <div className="mt-1 text-xs text-slate-500">{formatDateTime(note.created_at)}</div>
                </div>
              )) : <EmptyState message="No internal notes yet." />}
            </div>
          </Card>
        </main>

        <aside className="space-y-5">
          <Card title="Customer">
            <dl className="space-y-3 text-sm">
              <Info label="Name" value={lead.client?.name} />
              <Info label="Company" value={lead.client?.company_name} />
              <Info label="Phone" value={phone} copyable />
              <Info label="Telegram" value={lead.client?.telegram_username ? `@${lead.client.telegram_username}` : lead.client?.telegram_user_id} />
              <Info label="City" value={lead.city || lead.client?.city || state?.city} />
            </dl>
          </Card>

          <Card title="Product / Order">
            <dl className="space-y-3 text-sm">
              <Info label="Product query" value={state?.product_query} />
              <Info label="Matched product" value={state?.matched_product_name} copyable />
              <Info label="SKU" value={state?.matched_product_sku} copyable />
              <Info label="Quantity" value={state?.quantity_value ? `${state.quantity_value} ${state.quantity_unit || ""}` : undefined} />
              <Info label="Pack weight" value={state?.pack_weight_kg ? `${state.pack_weight_kg} kg` : undefined} />
              <Info label="Budget" value={state?.budget_kzt ? `${state.budget_kzt} KZT` : undefined} />
            </dl>
          </Card>

          <Card title="Follow-up">
            <form onSubmit={scheduleFollowUp} className="space-y-3">
              <input className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm" type="datetime-local" value={followUpAt} onChange={(event) => setFollowUpAt(event.target.value)} />
              <textarea className="min-h-20 w-full rounded-md border border-slate-300 px-3 py-2 text-sm" value={followUpNote} onChange={(event) => setFollowUpNote(event.target.value)} placeholder="Follow-up note" />
              <div className="flex flex-wrap gap-2">
                <QuickDate label="Today" setFollowUpAt={setFollowUpAt} days={0} />
                <QuickDate label="Tomorrow" setFollowUpAt={setFollowUpAt} days={1} />
                <QuickDate label="3 days" setFollowUpAt={setFollowUpAt} days={3} />
              </div>
              <button disabled={submitting === "follow-up"} className="rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white disabled:opacity-50">Schedule</button>
              {lead.next_follow_up_at && !lead.follow_up_completed_at && (
                <button type="button" disabled={submitting === "follow-up"} onClick={completeFollowUp} className="ml-2 rounded-md border border-slate-300 px-3 py-2 text-sm">Mark done</button>
              )}
            </form>
          </Card>

          <Card title="Operations">
            <dl className="space-y-3 text-sm">
              <Info label="Assigned manager" value={lead.assigned_user_id || "Unassigned"} />
              <Info label="Manager notification" value={lead.manager_notification_status || "-"} />
              <Info label="Bot takeover" value={lead.takeover_active ? "Paused" : "Active"} />
              <Info label="Source" value={lead.source} />
            </dl>
          </Card>
        </aside>
      </div>
    </div>
  );
}

function Card({ title, children }: { title: string; children: React.ReactNode }) {
  return <section className="rounded-md border border-slate-200 bg-white p-5"><h3 className="mb-4 font-semibold">{title}</h3>{children}</section>;
}

function Info({ label, value, copyable = false }: { label: string; value?: string | number | null; copyable?: boolean }) {
  const display = value || "Not provided";
  return (
    <div>
      <dt className="text-xs uppercase text-slate-500">{label}</dt>
      <dd className="mt-1 flex items-center gap-2 font-medium">
        <span>{display}</span>
        {copyable && value && <button type="button" className="rounded border border-slate-300 px-2 py-0.5 text-xs" onClick={() => navigator.clipboard.writeText(String(value))}>Copy</button>}
      </dd>
    </div>
  );
}

function MessageBubble({ message }: { message: Message }) {
  const sender = message.sender_type || (message.direction === "in" ? "client" : message.direction === "system" ? "system" : "bot");
  const isCustomer = sender === "client";
  const isSystem = sender === "system";
  const isManager = sender === "manager";
  const label = sender === "client" ? "Client" : sender === "manager" ? message.author_name || "Manager" : sender === "bot" ? "AI assistant" : "System";
  return (
    <div className={`flex ${isSystem ? "justify-center" : isCustomer ? "justify-start" : "justify-end"}`}>
      <div
        className={`max-w-[78%] rounded-md px-3 py-2 ${
          isSystem
            ? "bg-slate-100 text-slate-500"
            : isCustomer
              ? "bg-white ring-1 ring-slate-200"
              : isManager
                ? "bg-indigo-700 text-white"
                : "bg-slate-900 text-white"
        }`}
      >
        <div className="mb-1 text-xs opacity-70">{label} · {formatDateTime(message.created_at)}</div>
        <p className="whitespace-pre-wrap text-sm">{message.text}</p>
      </div>
    </div>
  );
}

function QuickDate({ label, days, setFollowUpAt }: { label: string; days: number; setFollowUpAt: (value: string) => void }) {
  return <button type="button" className="rounded-md border border-slate-300 px-2 py-1 text-xs" onClick={() => setFollowUpAt(toInputDateTime(new Date(Date.now() + days * 86400000).toISOString()))}>{label}</button>;
}

function toInputDateTime(value: string) {
  const date = new Date(value);
  date.setMinutes(date.getMinutes() - date.getTimezoneOffset());
  return date.toISOString().slice(0, 16);
}
