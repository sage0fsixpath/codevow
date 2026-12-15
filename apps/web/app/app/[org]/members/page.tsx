"use client";

import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { Crumbs } from "@/components/shell";
import { useSession } from "@/components/session";
import { Button, ErrorBox, Field, Panel, Skeleton } from "@/components/ui";
import { api, ApiError, fmtDate, useApi } from "@/lib/api";
import type { Role } from "@/lib/types";

const ROLES: { value: Role; text: string }[] = [
  { value: "owner", text: "Owner: everything, including other owners" },
  { value: "admin", text: "Admin: members, runners, projects" },
  { value: "developer", text: "Developer: projects and results" },
  { value: "reviewer", text: "Reviewer: read results" },
  { value: "billing", text: "Billing manager: read (billing is not available yet)" },
  { value: "viewer", text: "Viewer: read results" },
];

interface Member { user_id: string; email: string; name: string; role: Role; since: string }

export default function Members() {
  const { org } = useParams<{ org: string }>();
  const router = useRouter();
  const { me, reload: reloadMe } = useSession();
  const myRole = me.organizations.find((o) => o.slug === org)?.role;
  const canManage = myRole === "owner" || myRole === "admin";
  const { data, error, loading, reload } = useApi<{ items: Member[] }>(`/organizations/${org}/members`);
  const [actionError, setActionError] = useState<ApiError | null>(null);

  async function act(fn: () => Promise<unknown>) {
    try { await fn(); setActionError(null); reload(); } catch (e) { if (e instanceof ApiError) setActionError(e); }
  }

  const invites = useApi<{ items: { id: string; email: string; role: Role; expires_at: string }[] }>(canManage ? `/organizations/${org}/invitations` : null);
  const [sentTo, setSentTo] = useState("");

  async function invite(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const body = Object.fromEntries(new FormData(form)) as Record<string, string>;
    try {
      await api(`/organizations/${org}/invitations`, { method: "POST", body });
      setActionError(null); setSentTo(body.email); form.reset(); invites.reload();
    } catch (err) { if (err instanceof ApiError) setActionError(err); }
  }

  const roles = myRole === "owner" ? ROLES : ROLES.filter((r) => r.value !== "owner");

  return (
    <>
      <Crumbs items={[{ href: `/app/${org}`, label: "Overview" }, { label: "Members" }]} />
      <h1 className="mb-4 font-display text-2xl font-semibold">Members</h1>
      <ErrorBox error={error ?? actionError} />
      {loading && !data ? <Skeleton /> : (
        <div className="mt-2 overflow-x-auto rounded-md border border-line bg-white dark:border-line-d dark:bg-ink-2">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-slate dark:text-slate-d">
              <tr><th className="px-4 py-2 font-medium">Person</th><th className="font-medium">Role</th><th className="font-medium">Member since</th><th className="pr-4" /></tr>
            </thead>
            <tbody>
              {data?.items.map((m) => {
                const self = m.user_id === me.user.id;
                const editable = canManage && !self && (myRole === "owner" || m.role !== "owner");
                return (
                  <tr key={m.user_id} className="border-t border-line dark:border-line-d">
                    <td className="px-4 py-2"><p className="font-medium">{m.name}{self ? " (you)" : ""}</p><p className="text-xs text-slate dark:text-slate-d">{m.email}</p></td>
                    <td>
                      {editable ? (
                        <select aria-label={`Role for ${m.email}`} value={m.role}
                          onChange={(e) => act(() => api(`/organizations/${org}/members/${m.user_id}`, { method: "PATCH", body: { role: e.target.value } }))}
                          className="rounded border border-line bg-white px-2 py-1 dark:border-line-d dark:bg-ink-2">
                          {roles.map((r) => <option key={r.value} value={r.value}>{r.value}</option>)}
                        </select>
                      ) : <span className="font-mono text-xs">{m.role}</span>}
                    </td>
                    <td>{fmtDate(m.since)}</td>
                    <td className="pr-4 text-right">
                      {self ? (
                        <Button variant="quiet" onClick={() => confirm("Leave this organization?") &&
                          act(async () => { await api(`/organizations/${org}/members/${m.user_id}`, { method: "DELETE" }); await reloadMe(); router.push("/app"); })}>Leave</Button>
                      ) : editable ? (
                        <Button variant="danger" onClick={() => confirm(`Remove ${m.email} from this organization?`) &&
                          act(() => api(`/organizations/${org}/members/${m.user_id}`, { method: "DELETE" }))}>Remove</Button>
                      ) : null}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {canManage ? (
        <Panel title="Invite someone" className="mt-6">
          {sentTo ? <p role="status" className="mb-3 text-sm">Invitation sent to {sentTo}. It expires in 7 days.</p> : null}
          <form onSubmit={invite} className="grid gap-4 sm:grid-cols-3">
            <Field label="Email" name="email" type="email" required hint="They can accept with an existing account or create one." />
            <label className="block text-sm"><span className="font-medium">Role</span>
              <select name="role" defaultValue="developer" className="mt-1 block w-full rounded border border-line bg-white px-2.5 py-1.5 dark:border-line-d dark:bg-ink-2">
                {roles.map((r) => <option key={r.value} value={r.value}>{r.text}</option>)}
              </select>
            </label>
            <div className="self-end"><Button type="submit">Send invitation</Button></div>
          </form>
          {invites.data?.items.length ? (
            <div className="mt-5">
              <h3 className="mb-2 text-sm font-medium">Pending invitations</h3>
              <ul className="divide-y divide-line text-sm dark:divide-line-d">
                {invites.data.items.map((i) => (
                  <li key={i.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                    <span>{i.email} <span className="font-mono text-xs text-slate dark:text-slate-d">· {i.role} · expires {fmtDate(i.expires_at)}</span></span>
                    <Button variant="quiet" onClick={async () => { await api(`/organizations/${org}/invitations/${i.id}`, { method: "DELETE" }); invites.reload(); }}>Revoke</Button>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
        </Panel>
      ) : null}
    </>
  );
}
