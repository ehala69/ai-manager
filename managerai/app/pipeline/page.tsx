import { AppShell } from "@/components/AppShell";
import { PipelineBoard } from "@/components/PipelineBoard";

export default function PipelinePage() {
  return (
    <AppShell>
      <div className="mb-5">
        <h2 className="text-2xl font-semibold">Pipeline</h2>
        <p className="text-sm text-slate-500">Drag leads across sales stages. Handoff is controlled by AI escalation.</p>
      </div>
      <PipelineBoard />
    </AppShell>
  );
}
