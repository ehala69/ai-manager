"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { apiFetch, User } from "@/lib/api";

const nav = [
  ["/dashboard", "Dashboard"],
  ["/analytics", "Analytics"],
  ["/leads", "Leads"],
  ["/pipeline", "Pipeline"],
  ["/tasks", "Tasks / Follow-ups"],
  ["/clients", "Clients"],
  ["/catalog", "Catalog"],
  ["/knowledge", "Knowledge"],
  ["/sync", "Sync"],
  ["/settings", "Settings"],
];

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);

  useEffect(() => {
    apiFetch<User>("/api/me").then(setUser).catch(() => setUser(null));
  }, []);

  async function logout() {
    await apiFetch("/api/auth/logout", { method: "POST" }).catch(() => null);
    setUser(null);
    router.push("/login");
  }

  const sidebar = (
    <>
      <div className="mb-8">
        <p className="text-sm font-medium text-slate-500">AI Manager</p>
        <h1 className="text-xl font-semibold">Wholesale CRM</h1>
      </div>
      <nav className="space-y-1">
        {nav.map(([href, label]) => {
          const active = pathname === href || pathname.startsWith(`${href}/`);
          return (
            <Link
              key={href}
              href={href}
              onClick={() => setMenuOpen(false)}
              className={`block rounded-md px-3 py-2 text-sm font-medium ${
                active ? "bg-slate-950 text-white" : "text-slate-700 hover:bg-slate-100"
              }`}
            >
              {label}
            </Link>
          );
        })}
      </nav>
    </>
  );

  return (
    <div className="min-h-screen bg-slate-50 text-slate-950">
      <aside className="fixed inset-y-0 left-0 hidden w-64 border-r border-slate-200 bg-white px-4 py-5 md:block">{sidebar}</aside>
      {menuOpen && (
        <div className="fixed inset-0 z-30 bg-slate-950/30 md:hidden" onClick={() => setMenuOpen(false)}>
          <aside className="h-full w-72 bg-white px-4 py-5" onClick={(event) => event.stopPropagation()}>{sidebar}</aside>
        </div>
      )}
      <main className="md:pl-64">
        <header className="sticky top-0 z-20 border-b border-slate-200 bg-white/90 px-5 py-4 backdrop-blur">
          <div className="flex items-center justify-between gap-3">
            <button className="rounded-md border border-slate-300 px-3 py-1.5 text-sm md:hidden" onClick={() => setMenuOpen(true)}>
              Menu
            </button>
            <div className="hidden text-sm text-slate-500 md:block">Manager workspace</div>
            <div className="flex items-center gap-3 text-sm">
              {user ? (
                <>
                  <div className="hidden text-right sm:block">
                    <div className="font-medium">{user.email}</div>
                    <div className="text-xs uppercase text-slate-500">{user.role}</div>
                  </div>
                  <button onClick={logout} className="rounded-md border border-slate-300 px-3 py-1.5">Logout</button>
                </>
              ) : (
                <Link href="/login" className="rounded-md border border-slate-300 px-3 py-1.5">Login</Link>
              )}
            </div>
          </div>
        </header>
        <div className="p-5">{children}</div>
      </main>
    </div>
  );
}
