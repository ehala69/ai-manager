"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";
import { apiFetch, formatDateTime, Lead, MANUAL_STATUS_OPTIONS, STATUS_OPTIONS, statusLabel, updateLeadStatus } from "@/lib/api";
import { AIScoreBadge, AttentionBadges, customerName, productName, StatusBadge } from "./CRM";
import { EmptyState, ErrorState, LoadingState } from "./DataState";

type Props = {
  limit?: number;
  attentionOnly?: boolean;
  initialScope?: string;
};

export function LeadTable({ limit, attentionOnly = false, initialScope }: Props) {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const [scope, setScope] = useState(initialScope || (attentionOnly ? "attention" : "all"));
  const [submitting, setSubmitting] = useState("");

  const params = useMemo(() => {
    const search = new URLSearchParams();
    search.set("limit", String(limit || 200));
    if (query) search.set("q", query);
    if (status) search.set("status", status);
    if (scope === "mine") search.set("mine", "true");
    if (scope === "unassigned") search.set("unassigned", "true");
    if (scope === "needs_manager") search.set("needs_manager", "true");
    if (scope === "unassigned_escalated") search.set("unassigned_escalated", "true");
    if (scope === "hot") search.set("hot", "true");
    return search.toString();
  }, [limit, query, status, scope]);

  useEffect(() => {
    apiFetch<Lead[]>(`/api/leads?${params}`)
      .then((data) => setLeads(attentionOnly ? data.filter(needsAttention).slice(0, limit || 10) : data))
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [params, limit, attentionOnly]);

  async function claim(id: string) {
    setSubmitting(id);
    try {
      const updated = await apiFetch<Lead>(`/api/leads/${id}/claim`, { method: "POST" });
      setLeads((current) => current.map((lead) => (lead.id === id ? updated : lead)));
    } finally {
      setSubmitting("");
    }
  }

  async function changeStatus(id: string, nextStatus: string) {
    const reason = nextStatus === "lost" ? window.prompt("Lost reason is required")?.trim() : undefined;
    if (nextStatus === "lost" && !reason) return;
    setSubmitting(id);
    try {
      const updated = await updateLeadStatus(id, nextStatus, reason);
      setLeads((current) => current.map((lead) => (lead.id === id ? updated : lead)));
    } finally {
      setSubmitting("");
    }
  }

  if (loading) return <LoadingState />;
  if (error) return <ErrorState message={error} />;

  return (
    <div className="space-y-3">
      {!attentionOnly && (
        <div className="rounded-md border border-slate-200 bg-white p-3">
          <div className="grid gap-3 md:grid-cols-[1fr_180px_180px]">
            <input
              className="rounded-md border border-slate-300 px-3 py-2 text-sm"
              placeholder="Search customer, phone, Telegram, product, city..."
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
            <select className="rounded-md border border-slate-300 px-3 py-2 text-sm" value={status} onChange={(event) => setStatus(event.target.value)}>
              <option value="">All statuses</option>
              {STATUS_OPTIONS.map((item) => <option key={item} value={item}>{statusLabel(item)}</option>)}
            </select>
            <select className="rounded-md border border-slate-300 px-3 py-2 text-sm" value={scope} onChange={(event) => setScope(event.target.value)}>
              <option value="all">All leads</option>
              <option value="mine">My leads</option>
              <option value="unassigned">Unassigned</option>
              <option value="needs_manager">Needs manager</option>
              <option value="unassigned_escalated">Unassigned escalated</option>
              <option value="hot">Hot leads</option>
            </select>
          </div>
        </div>
      )}
      {!leads.length ? (
        <EmptyState message={attentionOnly ? "No leads need attention right now." : "No leads match these filters."} />
      ) : (
        <div className="overflow-x-auto rounded-md border border-slate-200 bg-white">
          <table className="w-full min-w-[980px] border-collapse text-left text-sm">
            <thead className="bg-slate-100 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Lead</th>
                <th className="px-4 py-3">Product</th>
                <th className="px-4 py-3">City</th>
                <th className="px-4 py-3">Phone</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Score</th>
                <th className="px-4 py-3">Attention</th>
                <th className="px-4 py-3">Follow-up</th>
                <th className="px-4 py-3">Actions</th>
              </tr>
            </thead>
            <tbody>
              {leads.map((lead) => (
                <tr key={lead.id} className={`border-t border-slate-100 align-top ${lead.needs_manager ? "bg-amber-50/50" : ""}`}>
                  <td className="px-4 py-3">
                    <Link className="font-medium text-slate-950 hover:underline" href={`/leads/${lead.id}`}>{customerName(lead)}</Link>
                    <div className="text-xs text-slate-500">{lead.summary || lead.suggested_next_action || "No summary"}</div>
                  </td>
                  <td className="px-4 py-3">
                    <div>{productName(lead)}</div>
                    <div className="text-xs text-slate-500">{lead.conversation_state?.matched_product_sku || "-"}</div>
                  </td>
                  <td className="px-4 py-3">{lead.city || lead.client?.city || lead.conversation_state?.city || "-"}</td>
                  <td className="px-4 py-3">{lead.client?.phone || lead.conversation_state?.phone || "-"}</td>
                  <td className="px-4 py-3"><StatusBadge status={lead.status} /></td>
                  <td className="px-4 py-3"><AIScoreBadge score={lead.ai_score} /></td>
                  <td className="px-4 py-3"><AttentionBadges lead={lead} /></td>
                  <td className="px-4 py-3 text-slate-600">{formatDateTime(lead.next_follow_up_at)}</td>
                  <td className="px-4 py-3">
                    <div className="flex flex-wrap gap-2">
                      <Link className="rounded-md border border-slate-300 px-2 py-1 text-xs" href={`/leads/${lead.id}`}>Open</Link>
                      {!lead.assigned_user_id && (
                        <button disabled={submitting === lead.id} onClick={() => claim(lead.id)} className="rounded-md bg-slate-950 px-2 py-1 text-xs text-white disabled:opacity-50">
                          Claim
                        </button>
                      )}
                      <select
                        className="rounded-md border border-slate-300 px-2 py-1 text-xs"
                        value={lead.status}
                        disabled={submitting === lead.id}
                        onChange={(event) => changeStatus(lead.id, event.target.value)}
                      >
                        {lead.status === "handoff" && <option value="handoff" disabled>{statusLabel("handoff")}</option>}
                        {MANUAL_STATUS_OPTIONS.map((item) => <option key={item} value={item}>{statusLabel(item)}</option>)}
                      </select>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function needsAttention(lead: Lead) {
  if (lead.needs_manager) return true;
  if (!lead.assigned_user_id) return true;
  if (lead.ai_score >= 80) return true;
  if (lead.manager_notification_status === "failed") return true;
  if (lead.next_follow_up_at && !lead.follow_up_completed_at && new Date(lead.next_follow_up_at) <= new Date()) return true;
  return ["new", "qualified", "handoff"].includes(lead.status);
}
