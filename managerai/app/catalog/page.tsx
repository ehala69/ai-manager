import { AppShell } from "@/components/AppShell";
import { CatalogBrowser } from "@/components/CatalogBrowser";

export default function CatalogPage() {
  return (
    <AppShell>
      <div className="mb-5">
        <h2 className="text-2xl font-semibold">Catalog</h2>
        <p className="text-sm text-slate-500">Readonly product catalog used by the bot and managers.</p>
      </div>
      <CatalogBrowser />
    </AppShell>
  );
}
