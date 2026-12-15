"use client";

import Link from "next/link";
import { Logo, SignOut } from "@/components/shell";
import { useSession } from "@/components/session";
import { Button, ErrorBox, Panel, Skeleton, ThemeToggle } from "@/components/ui";
import { api, fmtDate, useApi } from "@/lib/api";

interface Sess { id: string; user_agent: string; ip: string; created_at: string; last_seen_at: string; current: boolean }

export default function Account() {
  const { me } = useSession();
  const { data, error, loading, reload } = useApi<{ items: Sess[] }>("/auth/sessions");

  return (
    <div className="mx-auto max-w-3xl px-4 py-8">
      <header className="mb-8 flex items-center justify-between">
        <Link href="/app"><Logo /></Link>
        <div className="flex items-center gap-1"><ThemeToggle /><SignOut /></div>
      </header>
      <h1 className="font-display text-2xl font-semibold">Account</h1>
      <p className="mt-1 text-sm text-slate dark:text-slate-d">{me.user.name} · {me.user.email}</p>
      <Panel title="Signed-in sessions" className="mt-6">
        <ErrorBox error={error} />
        {loading && !data ? <Skeleton /> : (
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-slate dark:text-slate-d">
              <tr><th className="py-1.5 font-medium">Device</th><th className="font-medium">IP</th><th className="font-medium">Last active</th><th /></tr>
            </thead>
            <tbody>
              {data?.items.map((s) => (
                <tr key={s.id} className="border-t border-line dark:border-line-d">
                  <td className="max-w-xs truncate py-2" title={s.user_agent}>{s.user_agent || "Unknown"}</td>
                  <td className="font-mono text-xs">{s.ip}</td>
                  <td>{fmtDate(s.last_seen_at)}</td>
                  <td className="text-right">
                    {s.current ? <span className="text-xs text-slate dark:text-slate-d">This device</span> : (
                      <Button variant="danger" onClick={async () => { await api(`/auth/sessions/${s.id}`, { method: "DELETE" }); reload(); }}>
                        Sign out device
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Panel>
    </div>
  );
}
