"use client";

import { useEffect, useMemo, useState } from "react";
import {
  AnalyticsFunnel,
  AnalyticsOverview,
  getAnalyticsFunnel,
  getAnalyticsOverview,
  getManagerAnalytics,
  getOfferAnalytics,
  getSourceAnalytics,
  ManagerAnalytics,
  OfferAnalytics,
  SourceAnalytics,
} from "@/lib/api";
import { KpiCard } from "./CRM";
import { ErrorState, LoadingState } from "./DataState";

type RangeKey = "today" | "7d" | "30d" | "month" | "custom";

export function AnalyticsDashboard() {
  const [range, setRange] = useState<RangeKey>("30d");
  const [customFrom, setCustomFrom] = useState("");
  const [customTo, setCustomTo] = useState("");
  const [overview, setOverview] = useState<AnalyticsOverview | null>(null);
  const [funnel, setFunnel] = useState<AnalyticsFunnel | null>(null);
  const [managers, setManagers] = useState<ManagerAnalytics[]>([]);
  const [sources, setSources] = useState<SourceAnalytics[]>([]);
  const [offers, setOffers] = useState<OfferAnalytics | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const bounds = useMemo(() => getRangeBounds(range, customFrom, customTo), [range, customFrom, customTo]);

  useEffect(() => {
    let cancelled = false;
    Promise.all([
      getAnalyticsOverview(bounds.from, bounds.to),
      getAnalyticsFunnel(bounds.from, bounds.to),
      getManagerAnalytics(bounds.from, bounds.to),
      getSourceAnalytics(bounds.from, bounds.to),
      getOfferAnalytics(bounds.from, bounds.to),
    ])
      .then(([overviewData, funnelData, managerData, sourceData, offerData]) => {
        if (cancelled) return;
        setOverview(overviewData);
        setFunnel(funnelData);
        setManagers([...managerData].sort((a, b) => b.conversion_rate - a.conversion_rate || b.won - a.won));
        setSources(sourceData);
        setOffers(offerData);
        setError("");
      })
      .catch((err) => {
        if (!cancelled) setError(err instanceof Error ? err.message : "Failed to load analytics");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [bounds.from, bounds.to]);

  return (
    <div className="space-y-5">
      <section className="rounded-md border border-slate-200 bg-white p-4">
        <div className="grid gap-3 lg:grid-cols-[1fr_180px_180px]">
          <select className="rounded-md border border-slate-300 px-3 py-2 text-sm" value={range} onChange={(event) => setRange(event.target.value as RangeKey)}>
            <option value="today">Today</option>
            <option value="7d">Last 7 days</option>
            <option value="30d">Last 30 days</option>
            <option value="month">This month</option>
            <option value="custom">Custom range</option>
          </select>
          <input className="rounded-md border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100" type="date" value={customFrom} onChange={(event) => setCustomFrom(event.target.value)} disabled={range !== "custom"} />
          <input className="rounded-md border border-slate-300 px-3 py-2 text-sm disabled:bg-slate-100" type="date" value={customTo} onChange={(event) => setCustomTo(event.target.value)} disabled={range !== "custom"} />
        </div>
      </section>

      {loading && <LoadingState />}
      {error && <ErrorState message={error} />}

      {overview && (
        <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <KpiCard label="Total Leads" value={overview.total_leads} />
          <KpiCard label="Qualified Leads" value={overview.qualified_leads} />
          <KpiCard label="Needs Manager" value={overview.needs_manager_leads} />
          <KpiCard label="Offers Sent" value={overview.offers_sent} />
          <KpiCard label="Offers Accepted" value={overview.offers_accepted} />
          <KpiCard label="Won" value={overview.won_leads} />
          <KpiCard label="Lost" value={overview.lost_leads} />
          <KpiCard label="Conversion Rate" value={overview.conversion_rate} hint="%" />
        </section>
      )}

      {funnel && (
        <section className="rounded-md border border-slate-200 bg-white p-5">
          <div className="mb-4">
            <h3 className="font-semibold">Current pipeline snapshot</h3>
            <p className="text-sm text-slate-500">Snapshot counts use current lead state and offer timestamps, not historical stage duration.</p>
          </div>
          <div className="space-y-3">
            <SnapshotBar label="New" value={funnel.new} previous={funnel.new} />
            <SnapshotBar label="Qualified" value={funnel.qualified} previous={funnel.new} />
            <SnapshotBar label="Handoff" value={funnel.handoff} previous={funnel.qualified} />
            <SnapshotBar label="Offer Sent" value={funnel.offer_sent} previous={funnel.handoff} />
            <SnapshotBar label="Won" value={funnel.won} previous={funnel.offer_sent} />
          </div>
        </section>
      )}

      <div className="grid gap-5 xl:grid-cols-[1.35fr_1fr]">
        <TableCard title="Manager leaderboard">
          <table className="w-full min-w-[780px] text-left text-sm">
            <thead className="bg-slate-100 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-3 py-2">Manager</th>
                <th className="px-3 py-2">Leads</th>
                <th className="px-3 py-2">Replies</th>
                <th className="px-3 py-2">Offers Sent</th>
                <th className="px-3 py-2">Accepted</th>
                <th className="px-3 py-2">Won</th>
                <th className="px-3 py-2">Lost</th>
                <th className="px-3 py-2">Conversion %</th>
              </tr>
            </thead>
            <tbody>
              {managers.map((row) => (
                <tr key={row.user_id} className="border-t border-slate-100">
                  <td className="px-3 py-2 font-medium">{row.name}</td>
                  <td className="px-3 py-2">{row.leads}</td>
                  <td className="px-3 py-2">{row.manager_replies}</td>
                  <td className="px-3 py-2">{row.offers_sent}</td>
                  <td className="px-3 py-2">{row.offers_accepted}</td>
                  <td className="px-3 py-2">{row.won}</td>
                  <td className="px-3 py-2">{row.lost}</td>
                  <td className="px-3 py-2">{row.conversion_rate}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableCard>

        {offers && (
          <section className="rounded-md border border-slate-200 bg-white p-5">
            <h3 className="mb-4 font-semibold">Offer analytics</h3>
            <div className="grid gap-3 sm:grid-cols-2">
              <MiniMetric label="Created" value={offers.created} />
              <MiniMetric label="Sent" value={offers.sent} />
              <MiniMetric label="Accepted" value={offers.accepted} />
              <MiniMetric label="Declined" value={offers.declined} />
              <MiniMetric label="Expired" value={offers.expired} hint="Uses updated time until expired_at exists." />
              <MiniMetric label="Acceptance Rate" value={`${offers.acceptance_rate}%`} />
            </div>
          </section>
        )}
      </div>

      <TableCard title="Source analytics">
        <table className="w-full min-w-[560px] text-left text-sm">
          <thead className="bg-slate-100 text-xs uppercase text-slate-500">
            <tr>
              <th className="px-3 py-2">Source</th>
              <th className="px-3 py-2">Leads</th>
              <th className="px-3 py-2">Won</th>
              <th className="px-3 py-2">Lost</th>
              <th className="px-3 py-2">Conversion %</th>
            </tr>
          </thead>
          <tbody>
            {sources.map((row) => (
              <tr key={row.source} className="border-t border-slate-100">
                <td className="px-3 py-2 font-medium">{row.source}</td>
                <td className="px-3 py-2">{row.leads}</td>
                <td className="px-3 py-2">{row.won}</td>
                <td className="px-3 py-2">{row.lost}</td>
                <td className="px-3 py-2">{row.conversion_rate}%</td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableCard>
    </div>
  );
}

function SnapshotBar({ label, value, previous }: { label: string; value: number; previous: number }) {
  const max = Math.max(previous, value, 1);
  const width = Math.max(4, Math.round((value / max) * 100));
  const drop = previous > 0 ? Math.max(0, Math.round((1 - value / previous) * 100)) : 0;
  return (
    <div>
      <div className="mb-1 flex items-center justify-between text-sm">
        <span className="font-medium">{label}</span>
        <span className="text-slate-500">{value} / drop-off {drop}%</span>
      </div>
      <div className="h-3 rounded bg-slate-100">
        <div className="h-3 rounded bg-slate-900" style={{ width: `${width}%` }} />
      </div>
    </div>
  );
}

function TableCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="rounded-md border border-slate-200 bg-white p-5">
      <h3 className="mb-4 font-semibold">{title}</h3>
      <div className="overflow-x-auto">{children}</div>
    </section>
  );
}

function MiniMetric({ label, value, hint }: { label: string; value: number | string; hint?: string }) {
  return (
    <div className="rounded-md bg-slate-50 p-3">
      <div className="text-sm text-slate-500">{label}</div>
      <div className="mt-1 text-xl font-semibold">{value}</div>
      {hint && <div className="mt-1 text-xs text-slate-500">{hint}</div>}
    </div>
  );
}

function getRangeBounds(range: RangeKey, customFrom: string, customTo: string) {
  const now = new Date();
  const today = startOfDay(now);
  if (range === "today") return { from: today.toISOString(), to: addDays(today, 1).toISOString() };
  if (range === "7d") return { from: addDays(today, -6).toISOString(), to: addDays(today, 1).toISOString() };
  if (range === "30d") return { from: addDays(today, -29).toISOString(), to: addDays(today, 1).toISOString() };
  if (range === "month") return { from: new Date(today.getFullYear(), today.getMonth(), 1).toISOString(), to: addDays(today, 1).toISOString() };
  return {
    from: customFrom ? startOfDay(new Date(`${customFrom}T00:00:00`)).toISOString() : undefined,
    to: customTo ? addDays(startOfDay(new Date(`${customTo}T00:00:00`)), 1).toISOString() : undefined,
  };
}

function startOfDay(value: Date) {
  return new Date(value.getFullYear(), value.getMonth(), value.getDate());
}

function addDays(value: Date, days: number) {
  return new Date(value.getFullYear(), value.getMonth(), value.getDate() + days);
}
