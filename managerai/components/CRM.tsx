import { Lead, statusLabel } from "@/lib/api";

export function StatusBadge({ status }: { status: string }) {
  const tone =
    {
      new: "bg-blue-50 text-blue-700 ring-blue-200",
      qualified: "bg-emerald-50 text-emerald-700 ring-emerald-200",
      handoff: "bg-amber-50 text-amber-700 ring-amber-200",
      in_progress: "bg-indigo-50 text-indigo-700 ring-indigo-200",
      closed: "bg-slate-900 text-white ring-slate-900",
      lost: "bg-red-50 text-red-700 ring-red-200",
    }[status] || "bg-slate-50 text-slate-700 ring-slate-200";
  return <span className={`inline-flex rounded-full px-2 py-1 text-xs font-medium ring-1 ${tone}`}>{statusLabel(status)}</span>;
}

export function AIScoreBadge({ score }: { score: number }) {
  const tone = score >= 80 ? "bg-red-600" : score >= 60 ? "bg-amber-600" : "bg-slate-900";
  return <span className={`inline-flex rounded px-2 py-1 text-xs font-semibold text-white ${tone}`}>{score}</span>;
}

export function AttentionBadges({ lead }: { lead: Lead }) {
  const badges: string[] = [];
  if (lead.needs_manager) badges.push("Needs manager");
  if (lead.handoff_reason) badges.push(`Handoff: ${handoffReasonLabel(lead.handoff_reason)}`);
  if (!lead.assigned_user_id) badges.push("Unassigned");
  if (lead.ai_score >= 80) badges.push("Hot");
  if (lead.manager_notification_status === "failed") badges.push("Notify failed");
  if (lead.missing_fields?.length) badges.push(`Missing ${lead.missing_fields.join(", ")}`);
  if (lead.next_follow_up_at && !lead.follow_up_completed_at && new Date(lead.next_follow_up_at) < new Date()) badges.push("Overdue");
  if (!badges.length) return <span className="text-xs text-slate-400">-</span>;
  return (
    <div className="flex flex-wrap gap-1">
      {badges.map((badge) => (
        <span key={badge} className="rounded bg-slate-100 px-2 py-1 text-xs text-slate-700">{badge}</span>
      ))}
    </div>
  );
}

export function KpiCard({ label, value, hint }: { label: string; value: number; hint?: string }) {
  return (
    <div className="rounded-md border border-slate-200 bg-white p-4">
      <div className="text-sm text-slate-500">{label}</div>
      <div className="mt-1 text-2xl font-semibold">{value}</div>
      {hint && <div className="mt-1 text-xs text-slate-500">{hint}</div>}
    </div>
  );
}

export function customerName(lead: Lead) {
  return lead.client?.company_name || lead.client?.name || lead.client?.telegram_username || lead.client?.telegram_user_id || lead.id.slice(0, 8);
}

export function productName(lead: Lead) {
  return lead.conversation_state?.matched_product_name || lead.conversation_state?.product_query || "Not provided";
}

export function handoffReasonLabel(reason?: string) {
  if (!reason) return "-";
  return (
    {
      client_requested_manager: "Client requested manager",
      client_dissatisfied: "Client dissatisfied",
      commercial_negotiation: "Commercial negotiation",
      ready_to_buy: "Ready to buy",
      ai_low_confidence: "Low AI confidence",
      outside_known_context: "Outside known context",
      ai_cannot_answer: "AI cannot answer",
      stale_after_ai_response: "Stale after AI reply",
    }[reason] || reason.replaceAll("_", " ")
  );
}
