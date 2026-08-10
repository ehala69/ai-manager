import { AppShell } from "@/components/AppShell";
import { FollowUps } from "@/components/FollowUps";

export default function TasksPage() {
  return (
    <AppShell>
      <div className="mb-5">
        <h2 className="text-2xl font-semibold">Tasks / Follow-ups</h2>
        <p className="text-sm text-slate-500">Overdue, today, upcoming, and completed follow-up work.</p>
      </div>
      <FollowUps />
    </AppShell>
  );
}
