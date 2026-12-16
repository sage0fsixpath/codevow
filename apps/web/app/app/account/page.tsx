"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Logo, SignOut } from "@/components/shell";
import { LinkedSignIns } from "@/components/sso";
import { useSession } from "@/components/session";
import { Button, ErrorBox, Field, Panel, Skeleton, ThemeToggle } from "@/components/ui";
import { api, ApiError, fmtDate, setCsrf, useApi } from "@/lib/api";

interface Sess { id: string; user_agent: string; ip: string; created_at: string; last_seen_at: string; current: boolean }
interface Profile { name: string; email: string; email_verified: boolean; notify_email: boolean }

export default function Account() {
  const { me, reload: reloadMe } = useSession();
  const router = useRouter();
  const sessions = useApi<{ items: Sess[] }>("/auth/sessions");
  const profile = useApi<Profile>("/auth/profile");
  const [error, setError] = useState<ApiError | null>(null);
  const [note, setNote] = useState("");

  const patch = async (body: Partial<Profile>, msg: string) => {
    try { await api("/auth/me", { method: "PATCH", body }); setNote(msg); setError(null); profile.reload(); reloadMe(); }
    catch (e) { if (e instanceof ApiError) setError(e); }
  };

  async function deleteAccount(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const password = String(new FormData(e.currentTarget).get("password"));
    if (!confirm("Delete your account? Organizations where you are the only member are deleted too. This cannot be undone.")) return;
    try { await api("/auth/me", { method: "DELETE", body: { password } }); setCsrf(null); router.replace("/"); }
    catch (err) { if (err instanceof ApiError) setError(err); }
  }

  return (
    <div className="mx-auto max-w-3xl px-4 py-8">
      <header className="mb-8 flex items-center justify-between">
        <Link href="/app"><Logo /></Link>
        <div className="flex items-center gap-1"><ThemeToggle /><SignOut /></div>
      </header>
      <h1 className="font-display text-2xl font-semibold">Account</h1>
      <p className="mt-1 text-sm text-slate dark:text-slate-d">{me.user.email}</p>
      <div className="mt-6 space-y-6">
        <ErrorBox error={error} />
        {note ? <p role="status" className="text-sm">{note}</p> : null}

        <Panel title="Profile and email">
          {profile.loading && !profile.data ? <Skeleton /> : profile.data ? (
            <div className="space-y-4 text-sm">
              <form className="flex flex-wrap items-end gap-3" onSubmit={(e) => {
                e.preventDefault(); patch({ name: String(new FormData(e.currentTarget).get("name")) }, "Name saved.");
              }}>
                <div className="w-64"><Field label="Name" name="name" defaultValue={profile.data.name} required /></div>
                <Button type="submit" variant="quiet">Save name</Button>
              </form>
              <p>
                Email {profile.data.email_verified ? "confirmed." : "not confirmed yet."}{" "}
                {!profile.data.email_verified ? (
                  <button className="text-signal underline dark:text-signal-d"
                    onClick={async () => { await api("/auth/verify-email/send", { method: "POST" }); setNote(`Confirmation email sent to ${profile.data!.email}.`); }}>
                    Send confirmation email
                  </button>
                ) : null}
              </p>
              <label className="flex items-center gap-2">
                <input type="checkbox" checked={profile.data.notify_email} className="size-4 accent-signal"
                  onChange={(e) => patch({ notify_email: e.target.checked }, e.target.checked ? "Email notifications on." : "Email notifications off.")} />
                Email me about blocked releases, new regressions and exception requests
              </label>
              {!profile.data.email_verified ? <p className="text-xs text-slate dark:text-slate-d">Emails are only sent to confirmed addresses.</p> : null}
            </div>
          ) : null}
        </Panel>

        <LinkedSignIns />

        <Panel title="Signed-in sessions">
          <ErrorBox error={sessions.error} />
          {sessions.loading && !sessions.data ? <Skeleton /> : (
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-slate dark:text-slate-d">
                <tr><th className="py-1.5 font-medium">Device</th><th className="font-medium">IP</th><th className="font-medium">Last active</th><th /></tr>
              </thead>
              <tbody>
                {sessions.data?.items.map((s) => (
                  <tr key={s.id} className="border-t border-line dark:border-line-d">
                    <td className="max-w-xs truncate py-2" title={s.user_agent}>{s.user_agent || "Unknown"}</td>
                    <td className="font-mono text-xs">{s.ip}</td>
                    <td>{fmtDate(s.last_seen_at)}</td>
                    <td className="text-right">
                      {s.current ? <span className="text-xs text-slate dark:text-slate-d">This device</span> : (
                        <Button variant="danger" onClick={async () => { await api(`/auth/sessions/${s.id}`, { method: "DELETE" }); sessions.reload(); }}>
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

        <Panel title="Delete account">
          <form onSubmit={deleteAccount} className="space-y-3 text-sm">
            <p>Removes your account and memberships. If you are the only owner of an organization that has other members,
              make someone else an owner first.</p>
            <div className="w-64"><Field label="Password" name="password" type="password" autoComplete="current-password" required /></div>
            <Button type="submit" variant="danger">Delete my account</Button>
          </form>
        </Panel>
      </div>
    </div>
  );
}
