"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { apiFetch, DashboardSummary, formatDateTime } from "@/lib/api";
import { KpiCard } from "./CRM";
import { LeadTable } from "./LeadTable";
import { EmptyState, ErrorState, LoadingState } from "./DataState";

type Activity = {
  id: string;
  lead_id: string;
  event_type: string;
  note?: string;
  customer?: string;
  created_at: string;
};

export function DashboardWorkbench() {
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [activity, setActivity] = useState<Activity[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([apiFetch<DashboardSummary>("/api/dashboard/summary"), apiFetch<Activity[]>("/api/dashboard/activity")])
      .then(([summaryData, activityData]) => {
        setSummary(summaryData);
        setActivity(activityData);
      })
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  if (loading) return <LoadingState />;
  if (error) return <ErrorState message={error} />;
  if (!summary) return <EmptyState message="Dashboard summary is unavailable." />;
  const overdueFollowups = summary.overdue_followups ?? summary.overdue_follow_ups;

  return (
    <div className="space-y-5">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard label="New leads today" value={summary.new_today} />
        <KpiCard label="Unassigned leads" value={summary.unassigned} hint="Claim these first" />
        <KpiCard label="Hot leads" value={summary.hot} hint="AI score 80+" />
        <WarningKpi label="Overdue follow-ups" value={overdueFollowups} />
        <KpiCard label="Needs follow-up" value={summary.needs_follow_up} />
        <KpiCard label="In progress" value={summary.in_progress} />
        <KpiCard label="Failed notifications" value={summary.failed_notifications} />
        <KpiCard label="Needs manager" value={summary.needs_manager} hint="Escalated by AI" />
        <KpiCard label="Unassigned escalated" value={summary.unassigned_escalated} hint="Claim first" />
      </div>

      <section>
        <div className="mb-3 flex items-end justify-between gap-3">
          <div>
            <h3 className="font-semibold">Needs manager</h3>
            <p className="text-sm text-slate-500">AI escalations, customer manager requests, and stale bot conversations.</p>
          </div>
          <Link href="/leads" className="text-sm font-medium text-slate-700 hover:underline">Open leads</Link>
        </div>
        <LeadTable limit={10} initialScope="needs_manager" attentionOnly />
      </section>

      <section>
        <div className="mb-3 flex items-end justify-between gap-3">
          <div>
            <h3 className="font-semibold">Needs attention</h3>
            <p className="text-sm text-slate-500">New, hot, unassigned, overdue, or notification-failed leads.</p>
          </div>
          <Link href="/leads" className="text-sm font-medium text-slate-700 hover:underline">All leads</Link>
        </div>
        <LeadTable limit={10} attentionOnly />
      </section>

      <section className="rounded-md border border-slate-200 bg-white p-5">
        <div className="mb-4 flex items-end justify-between gap-3">
          <div>
            <h3 className="font-semibold">Recent activity</h3>
            <p className="text-sm text-slate-500">Latest lead events and manager actions.</p>
          </div>
          <Link href="/tasks" className="text-sm font-medium text-slate-700 hover:underline">Follow-ups</Link>
        </div>
        <div className="space-y-3">
          {activity.length ? activity.map((item) => (
            <Link key={item.id} href={`/leads/${item.lead_id}`} className="block rounded-md bg-slate-50 p-3 hover:bg-slate-100">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-sm font-medium">{item.customer || item.lead_id.slice(0, 8)}</span>
                <span className="text-xs text-slate-500">{formatDateTime(item.created_at)}</span>
              </div>
              <div className="text-sm text-slate-600">{item.event_type.replaceAll("_", " ")}{item.note ? `: ${item.note}` : ""}</div>
            </Link>
          )) : <EmptyState message="No recent activity yet." />}
        </div>
      </section>
    </div>
  );
}

function WarningKpi({ label, value }: { label: string; value: number }) {
  const urgent = value > 0;
  return (
    <div className={`rounded-md border p-4 ${urgent ? "border-amber-300 bg-amber-50" : "border-slate-200 bg-white"}`}>
      <div className={`text-sm ${urgent ? "text-amber-700" : "text-slate-500"}`}>{label}</div>
      <div className="mt-1 text-2xl font-semibold">{value}</div>
      {urgent && <div className="mt-1 text-xs text-amber-700">Requires manager attention</div>}
    </div>
  );
}
