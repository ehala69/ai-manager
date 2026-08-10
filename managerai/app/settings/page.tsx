import { AppShell } from "@/components/AppShell";
import { ResourceTable } from "@/components/ResourceTable";

export default function SettingsPage() {
  return (
    <AppShell>
      <div className="mb-5">
        <h2 className="text-2xl font-semibold">Settings</h2>
        <p className="text-sm text-slate-500">MOQ, delivery/payment text, and handoff rules.</p>
      </div>
      <ResourceTable path="/api/settings" title="Settings" />
    </AppShell>
  );
}
