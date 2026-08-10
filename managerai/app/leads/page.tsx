import { AppShell } from "@/components/AppShell";
import { LeadTable } from "@/components/LeadTable";

export default function LeadsPage() {
  return (
    <AppShell>
      <div className="mb-5">
        <h2 className="text-2xl font-semibold">Leads</h2>
        <p className="text-sm text-slate-500">Qualified Telegram leads, statuses, handoff, and AI Score.</p>
      </div>
      <LeadTable />
    </AppShell>
  );
}
