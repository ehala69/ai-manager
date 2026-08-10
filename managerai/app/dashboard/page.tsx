import { AppShell } from "@/components/AppShell";
import { DashboardWorkbench } from "@/components/DashboardWorkbench";

export default function DashboardPage() {
  return (
    <AppShell>
      <div className="mb-5">
        <h2 className="text-2xl font-semibold">Dashboard</h2>
        <p className="text-sm text-slate-500">Work queue, follow-ups, and urgent lead activity.</p>
      </div>
      <DashboardWorkbench />
    </AppShell>
  );
}
