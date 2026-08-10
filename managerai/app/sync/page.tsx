"use client";

import { useState } from "react";
import { AppShell } from "@/components/AppShell";
import { ResourceTable } from "@/components/ResourceTable";
import { apiFetch } from "@/lib/api";

export default function SyncPage() {
  const [message, setMessage] = useState("");

  async function trigger(path: string) {
    setMessage("");
    const result = await apiFetch<{ job_id: string; status: string }>(path, { method: "POST" });
    setMessage(`Queued job ${result.job_id}`);
  }

  return (
    <AppShell>
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-semibold">Sync</h2>
          <p className="text-sm text-slate-500">Google Sheets import/export jobs and errors.</p>
        </div>
        <div className="flex gap-2">
          <button onClick={() => trigger("/api/sync/sheets/import")} className="rounded-md border border-slate-300 px-3 py-2 text-sm">Import</button>
          <button onClick={() => trigger("/api/sync/sheets/export")} className="rounded-md bg-slate-950 px-3 py-2 text-sm text-white">Export</button>
        </div>
      </div>
      {message && <p className="mb-3 rounded-md bg-emerald-50 p-3 text-sm text-emerald-700">{message}</p>}
      <ResourceTable path="/api/sync/jobs" title="Sync Jobs" />
    </AppShell>
  );
}
