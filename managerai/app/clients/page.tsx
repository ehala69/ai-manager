import { AppShell } from "@/components/AppShell";
import { ClientList } from "@/components/ClientList";

export default function ClientsPage() {
  return (
    <AppShell>
      <div className="mb-5">
        <h2 className="text-2xl font-semibold">Clients</h2>
        <p className="text-sm text-slate-500">Telegram clients and captured contact fields.</p>
      </div>
      <ClientList />
    </AppShell>
  );
}
