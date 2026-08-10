"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { apiFetch, formatDateTime, Lead } from "@/lib/api";
import { customerName, StatusBadge } from "./CRM";
import { EmptyState, ErrorState, LoadingState } from "./DataState";

type Groups = {
  overdue: Lead[];
  today: Lead[];
  upcoming: Lead[];
  done: Lead[];
};

export function FollowUps() {
  const [groups, setGroups] = useState<Groups | null>(null);
  const [filter, setFilter] = useState("all");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    apiFetch<Groups>("/api/tasks/follow-ups")
      .then(setGroups)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function complete(id: string) {
    await apiFetch(`/api/leads/${id}/follow-up/complete`, { method: "POST" });
    await load();
  }

  if (loading) return <LoadingState />;
  if (error) return <ErrorState message={error} />;
  if (!groups) return <EmptyState message="Follow-ups are unavailable." />;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        {[
          ["all", "All"],
          ["overdue", "Overdue"],
          ["upcoming", "Upcoming"],
          ["completed", "Completed"],
        ].map(([value, label]) => (
          <button
            key={value}
            onClick={() => setFilter(value)}
            className={`rounded-md border px-3 py-1.5 text-sm ${filter === value ? "border-slate-950 bg-slate-950 text-white" : "border-slate-300 bg-white"}`}
          >
            {label}
          </button>
        ))}
      </div>
      <div className="grid gap-5 xl:grid-cols-2">
        {(filter === "all" || filter === "overdue") && <Group title="Overdue" leads={groups.overdue} complete={complete} urgent />}
        {(filter === "all" || filter === "upcoming") && <Group title="Today" leads={groups.today} complete={complete} />}
        {(filter === "all" || filter === "upcoming") && <Group title="Upcoming" leads={groups.upcoming} complete={complete} />}
        {(filter === "all" || filter === "completed") && <Group title="Done" leads={groups.done} complete={complete} done />}
      </div>
    </div>
  );
}

function Group({ title, leads, complete, urgent = false, done = false }: { title: string; leads: Lead[]; complete: (id: string) => void; urgent?: boolean; done?: boolean }) {
  return (
    <section className="rounded-md border border-slate-200 bg-white p-5">
      <h3 className="mb-4 font-semibold">{title}</h3>
      <div className="space-y-3">
        {leads.length ? leads.map((lead) => (
          <div key={lead.id} className={`rounded-md border p-3 ${urgent || lead.is_overdue ? "border-amber-300 bg-amber-50" : "border-transparent bg-slate-50"}`}>
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <Link href={`/leads/${lead.id}`} className="font-medium hover:underline">{customerName(lead)}</Link>
                  {lead.is_overdue && <span className="rounded bg-amber-200 px-2 py-1 text-xs font-medium text-amber-900">{overdueLabel(lead.overdue_minutes)}</span>}
                </div>
                <div className="text-sm text-slate-600">{lead.follow_up_note || lead.summary || "No follow-up note"}</div>
                <div className="text-xs text-slate-500">{formatDateTime(lead.next_follow_up_at)}</div>
                {lead.follow_up_reminder_count ? <div className="text-xs text-slate-500">Reminders sent: {lead.follow_up_reminder_count}</div> : null}
              </div>
              <StatusBadge status={lead.status} />
            </div>
            {!done && <button onClick={() => complete(lead.id)} className="mt-3 rounded-md border border-slate-300 px-3 py-1.5 text-xs">Mark done</button>}
          </div>
        )) : <EmptyState message={`No ${title.toLowerCase()} follow-ups.`} />}
      </div>
    </section>
  );
}

function overdueLabel(minutes?: number) {
  const value = Math.max(0, minutes || 0);
  if (value < 60) return `Overdue ${value} min`;
  if (value < 60 * 24) return `Overdue ${Math.floor(value / 60)} hr`;
  return `Overdue ${Math.floor(value / 1440)} days`;
}
