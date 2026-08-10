"use client";

import { useEffect, useMemo, useState } from "react";
import { apiFetch } from "@/lib/api";
import { EmptyState, ErrorState, LoadingState } from "./DataState";

type Client = {
  id: string;
  name?: string;
  phone?: string;
  company_name?: string;
  city?: string;
  telegram_user_id?: string;
  telegram_username?: string;
  created_at: string;
};

export function ClientList() {
  const [clients, setClients] = useState<Client[]>([]);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch<Client[]>("/api/clients").then(setClients).catch((err) => setError(err.message)).finally(() => setLoading(false));
  }, []);

  const filtered = useMemo(() => {
    const q = query.toLowerCase();
    return clients.filter((client) => [client.name, client.phone, client.company_name, client.city, client.telegram_user_id, client.telegram_username].some((value) => (value || "").toLowerCase().includes(q)));
  }, [clients, query]);

  if (loading) return <LoadingState />;
  if (error) return <ErrorState message={error} />;

  return (
    <div className="space-y-3">
      <input className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm" placeholder="Search clients by name, phone, city, Telegram..." value={query} onChange={(event) => setQuery(event.target.value)} />
      {!filtered.length ? <EmptyState message="No clients found." /> : (
        <div className="overflow-x-auto rounded-md border border-slate-200 bg-white">
          <table className="w-full min-w-[760px] text-left text-sm">
            <thead className="bg-slate-100 text-xs uppercase text-slate-500">
              <tr>
                <th className="px-4 py-3">Client</th>
                <th className="px-4 py-3">Phone</th>
                <th className="px-4 py-3">Telegram</th>
                <th className="px-4 py-3">City</th>
                <th className="px-4 py-3">Created</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((client) => (
                <tr key={client.id} className="border-t border-slate-100">
                  <td className="px-4 py-3">
                    <div className="font-medium">{client.company_name || client.name || client.id.slice(0, 8)}</div>
                    {client.company_name && client.name && <div className="text-xs text-slate-500">{client.name}</div>}
                  </td>
                  <td className="px-4 py-3">{client.phone || "-"}</td>
                  <td className="px-4 py-3">{client.telegram_username ? `@${client.telegram_username}` : client.telegram_user_id || "-"}</td>
                  <td className="px-4 py-3">{client.city || "-"}</td>
                  <td className="px-4 py-3 text-slate-500">{new Date(client.created_at).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
