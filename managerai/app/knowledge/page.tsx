import { AppShell } from "@/components/AppShell";
import { ResourceTable } from "@/components/ResourceTable";

export default function KnowledgePage() {
  return (
    <AppShell>
      <div className="mb-5">
        <h2 className="text-2xl font-semibold">Knowledge Base</h2>
        <p className="text-sm text-slate-500">FAQ, delivery, payment, scripts, objections, and promos.</p>
      </div>
      <ResourceTable path="/api/knowledge" title="Knowledge" />
    </AppShell>
  );
}
