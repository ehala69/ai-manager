import { AnalyticsDashboard } from "@/components/AnalyticsDashboard";
import { AppShell } from "@/components/AppShell";

export default function AnalyticsPage() {
  return (
    <AppShell>
      <div className="mb-5">
        <h2 className="text-2xl font-semibold">Analytics</h2>
        <p className="text-sm text-slate-500">Current-state sales metrics, pipeline snapshot, offers, sources, and manager performance.</p>
      </div>
      <AnalyticsDashboard />
    </AppShell>
  );
}
