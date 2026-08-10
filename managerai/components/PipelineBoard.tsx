"use client";

import Link from "next/link";
import { DragEvent, FormEvent, useEffect, useMemo, useState } from "react";
import { apiFetch, formatDateTime, Lead, updateLeadStatus } from "@/lib/api";
import { AIScoreBadge, AttentionBadges, customerName, productName, StatusBadge } from "./CRM";
import { EmptyState, ErrorState, LoadingState } from "./DataState";

const COLUMNS = [
  { status: "new", title: "New", droppable: true },
  { status: "qualified", title: "Qualified", droppable: true },
  { status: "handoff", title: "Handoff", droppable: false },
  { status: "in_progress", title: "In progress", droppable: true },
  { status: "closed", title: "Won", droppable: true },
  { status: "lost", title: "Lost", droppable: true },
];

type LostDialog = {
  leadId: string;
  reason: string;
} | null;

export function PipelineBoard() {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [assigned, setAssigned] = useState("");
  const [source, setSource] = useState("");
  const [needsManager, setNeedsManager] = useState(false);
  const [draggingId, setDraggingId] = useState("");
  const [submittingId, setSubmittingId] = useState("");
  const [lostDialog, setLostDialog] = useState<LostDialog>(null);

  const params = useMemo(() => {
    const search = new URLSearchParams();
    search.set("limit", "500");
    if (query.trim()) search.set("q", query.trim());
    if (assigned.trim()) search.set("assigned", assigned.trim());
    if (source.trim()) search.set("source", source.trim());
    if (needsManager) search.set("needs_manager", "true");
    return search.toString();
  }, [query, assigned, source, needsManager]);

  useEffect(() => {
    let cancelled = false;
    apiFetch<Lead[]>(`/api/leads?${params}`)
      .then((data) => {
        if (!cancelled) {
          setLeads(data);
          setError("");
        }
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load pipeline");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [params]);

  const grouped = useMemo(() => {
    const map = new Map<string, Lead[]>();
    for (const column of COLUMNS) map.set(column.status, []);
    for (const lead of leads) {
      const bucket = map.get(lead.status);
      if (bucket) bucket.push(lead);
    }
    return map;
  }, [leads]);

  async function moveLead(leadId: string, targetStatus: string, lostReason?: string) {
    const lead = leads.find((item) => item.id === leadId);
    if (!lead || lead.status === targetStatus || submittingId) return;
    const previous = leads;
    setSubmittingId(leadId);
    setError("");
    setLeads((current) => current.map((item) => (item.id === leadId ? { ...item, status: targetStatus } : item)));
    try {
      const updated = await updateLeadStatus(leadId, targetStatus, lostReason);
      setLeads((current) => current.map((item) => (item.id === leadId ? updated : item)));
    } catch (err) {
      setLeads(previous);
      setError(err instanceof Error ? err.message : "Status update failed");
    } finally {
      setSubmittingId("");
    }
  }

  function onDrop(event: DragEvent<HTMLElement>, targetStatus: string, droppable: boolean) {
    event.preventDefault();
    const leadId = event.dataTransfer.getData("text/plain");
    const lead = leads.find((item) => item.id === leadId);
    setDraggingId("");
    if (!lead || !droppable || targetStatus === "handoff") {
      setError("Handoff is controlled by escalation flow and cannot be set manually.");
      return;
    }
    if (targetStatus === "lost") {
      setLostDialog({ leadId, reason: "" });
      return;
    }
    void moveLead(leadId, targetStatus);
  }

  function confirmLost(event: FormEvent) {
    event.preventDefault();
    if (!lostDialog?.reason.trim()) return;
    const next = lostDialog;
    setLostDialog(null);
    void moveLead(next.leadId, "lost", next.reason.trim());
  }

  if (loading) return <LoadingState />;

  return (
    <div className="space-y-4">
      <div className="rounded-md border border-slate-200 bg-white p-3">
        <div className="grid gap-3 lg:grid-cols-[1fr_220px_160px_180px]">
          <input
            className="rounded-md border border-slate-300 px-3 py-2 text-sm"
            placeholder="Search customer, phone, product, city..."
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          <input
            className="rounded-md border border-slate-300 px-3 py-2 text-sm"
            placeholder="Assigned manager ID"
            value={assigned}
            onChange={(event) => setAssigned(event.target.value)}
          />
          <input
            className="rounded-md border border-slate-300 px-3 py-2 text-sm"
            placeholder="Source"
            value={source}
            onChange={(event) => setSource(event.target.value)}
          />
          <label className="flex items-center gap-2 rounded-md border border-slate-300 px-3 py-2 text-sm">
            <input type="checkbox" checked={needsManager} onChange={(event) => setNeedsManager(event.target.checked)} />
            Needs manager
          </label>
        </div>
      </div>

      {error && <ErrorState message={error} />}

      <div className="overflow-x-auto">
        <div className="grid min-w-[1280px] grid-cols-6 gap-3">
          {COLUMNS.map((column) => {
            const items = grouped.get(column.status) || [];
            return (
              <section
                key={column.status}
                onDragOver={(event) => event.preventDefault()}
                onDrop={(event) => onDrop(event, column.status, column.droppable)}
                className={`min-h-[520px] rounded-md border p-3 ${column.droppable ? "border-slate-200 bg-slate-50" : "border-amber-200 bg-amber-50/60"}`}
              >
                <div className="mb-3 flex items-center justify-between gap-2">
                  <h3 className="font-semibold">{column.title}</h3>
                  <span className="rounded bg-white px-2 py-1 text-xs text-slate-600 ring-1 ring-slate-200">{items.length}</span>
                </div>
                {!column.droppable && <div className="mb-3 rounded bg-white/80 p-2 text-xs text-amber-700">System controlled</div>}
                <div className="space-y-3">
                  {items.length ? items.map((lead) => (
                    <LeadCard
                      key={lead.id}
                      lead={lead}
                      dragging={draggingId === lead.id}
                      submitting={submittingId === lead.id}
                      onDragStart={(event) => {
                        event.dataTransfer.setData("text/plain", lead.id);
                        setDraggingId(lead.id);
                      }}
                      onDragEnd={() => setDraggingId("")}
                    />
                  )) : <EmptyState message="No leads" />}
                </div>
              </section>
            );
          })}
        </div>
      </div>

      {lostDialog && (
        <div className="fixed inset-0 z-40 flex items-center justify-center bg-slate-950/40 p-4">
          <form onSubmit={confirmLost} className="w-full max-w-md rounded-md bg-white p-5 shadow-xl">
            <h3 className="text-lg font-semibold">Mark lead as lost</h3>
            <p className="mt-1 text-sm text-slate-500">A lost reason is required before moving this lead to Lost.</p>
            <textarea
              className="mt-4 min-h-28 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              value={lostDialog.reason}
              onChange={(event) => setLostDialog({ ...lostDialog, reason: event.target.value })}
              placeholder="Why was this deal lost?"
            />
            <div className="mt-4 flex justify-end gap-2">
              <button type="button" className="rounded-md border border-slate-300 px-3 py-2 text-sm" onClick={() => setLostDialog(null)}>Cancel</button>
              <button disabled={!lostDialog.reason.trim()} className="rounded-md bg-slate-950 px-3 py-2 text-sm font-medium text-white disabled:opacity-50">
                Move to Lost
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

function LeadCard({
  lead,
  dragging,
  submitting,
  onDragStart,
  onDragEnd,
}: {
  lead: Lead;
  dragging: boolean;
  submitting: boolean;
  onDragStart: (event: DragEvent<HTMLElement>) => void;
  onDragEnd: () => void;
}) {
  const state = lead.conversation_state;
  const phone = lead.client?.phone || state?.phone;
  return (
    <article
      draggable={!submitting}
      onDragStart={onDragStart}
      onDragEnd={onDragEnd}
      className={`rounded-md border border-slate-200 bg-white p-3 shadow-sm ${dragging ? "opacity-50" : ""} ${submitting ? "pointer-events-none opacity-60" : ""}`}
    >
      <div className="mb-2 flex items-start justify-between gap-2">
        <Link href={`/leads/${lead.id}`} className="font-medium text-slate-950 hover:underline">{customerName(lead)}</Link>
        <StatusBadge status={lead.status} />
      </div>
      <div className="space-y-1 text-sm text-slate-600">
        <div className="font-medium text-slate-800">{productName(lead)}</div>
        <div>SKU: {state?.matched_product_sku || "-"}</div>
        <div>City: {lead.city || lead.client?.city || state?.city || "-"}</div>
        <div>Phone: {phone || (state?.contact_via_telegram_only ? "Telegram only" : "-")}</div>
        <div>Owner: {lead.assigned_user_id || "Unassigned"}</div>
        <div>Follow-up: {formatDateTime(lead.next_follow_up_at)}</div>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2">
        <AIScoreBadge score={lead.ai_score} />
        <AttentionBadges lead={lead} />
      </div>
      <Link href={`/leads/${lead.id}`} className="mt-3 inline-flex rounded-md border border-slate-300 px-2 py-1 text-xs">Open</Link>
    </article>
  );
}
