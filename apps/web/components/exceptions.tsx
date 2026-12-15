"use client";

import { useState } from "react";
import { api, ApiError, fmtDate, useApi } from "@/lib/api";
import { useRole, useSession } from "./session";
import { Button, Empty, ErrorBox, Field, Mono, Skeleton } from "./ui";

export interface Exc {
  id: string; project: string; finding_id: string; sdk_version: string | null; reason: string; owner: string | null;
  created_by: string | null; approved_by: string | null; approved_at: string | null; created_at: string;
  expires_on: string; status: "pending" | "active" | "expired" | "revoked";
}

const STATUS_STYLE: Record<Exc["status"], string> = {
  pending: "text-warn-text dark:text-warn-d", active: "text-pass-text dark:text-pass-d",
  expired: "text-slate dark:text-slate-d", revoked: "text-slate dark:text-slate-d line-through",
};

export function ExceptionList({ org, project, finding, onChange }: { org: string; project?: string; finding?: string; onChange?: () => void }) {
  const { me } = useSession();
  const { can } = useRole(org);
  const q = new URLSearchParams();
  if (project) q.set("project", project);
  if (finding) q.set("finding", finding);
  const { data, error, loading, reload } = useApi<{ items: Exc[] }>(`/organizations/${org}/exceptions?${q}`);
  const [actionError, setActionError] = useState<ApiError | null>(null);
  const act = async (path: string) => {
    try { await api(path, { method: "POST" }); setActionError(null); reload(); onChange?.(); }
    catch (e) { if (e instanceof ApiError) setActionError(e); }
  };

  if (loading && !data) return <Skeleton />;
  return (
    <div className="space-y-2">
      <ErrorBox error={error ?? actionError} />
      {data && !data.items.length ? <Empty title="No exceptions">Request one from a finding when a known regression must ship.</Empty> : null}
      <ul className="space-y-2">
        {data?.items.map((e) => (
          <li key={e.id} className="rounded-md border border-line bg-white p-3 text-sm dark:border-line-d dark:bg-ink-2">
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className={`font-mono text-xs uppercase tracking-wider ${STATUS_STYLE[e.status]}`}>{e.status}</span>
              <Mono>{e.finding_id}</Mono>
              <span className="text-slate dark:text-slate-d">{e.project}{e.sdk_version ? ` · SDK ${e.sdk_version}` : ""} · expires {e.expires_on}</span>
              <div className="ml-auto flex gap-2">
                {e.status === "pending" && can("manage") && e.created_by !== me.user.email ? (
                  <Button onClick={() => act(`/organizations/${org}/exceptions/${e.id}/approve`)}>Approve</Button>
                ) : null}
                {(e.status === "pending" || e.status === "active") && (can("manage") || e.created_by === me.user.email) ? (
                  <Button variant="danger" onClick={() => confirm("Revoke this exception? The finding will block releases again.")
                    && act(`/organizations/${org}/exceptions/${e.id}/revoke`)}>Revoke</Button>
                ) : null}
              </div>
            </div>
            <p className="mt-1">{e.reason}</p>
            <p className="mt-1 text-xs text-slate dark:text-slate-d">
              Owner {e.owner ?? "—"} · requested by {e.created_by ?? "—"} {fmtDate(e.created_at)}
              {e.approved_by ? ` · approved by ${e.approved_by} ${fmtDate(e.approved_at)}` : e.status === "pending" ? " · needs approval from a different admin or owner" : ""}
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function RequestException({ org, project, finding, sdkVersion, onDone }:
  { org: string; project: string; finding: string; sdkVersion: string; onDone: () => void }) {
  const [error, setError] = useState<ApiError | null>(null);
  const min = new Date(Date.now() + 86400000).toISOString().slice(0, 10);
  const max = new Date(Date.now() + 180 * 86400000).toISOString().slice(0, 10);
  return (
    <form className="grid gap-3 sm:grid-cols-2" onSubmit={async (ev) => {
      ev.preventDefault();
      const f = Object.fromEntries(new FormData(ev.currentTarget)) as Record<string, string>;
      try {
        await api(`/organizations/${org}/exceptions`, { method: "POST", body: {
          project, finding_id: finding, sdk_version: sdkVersion, reason: f.reason, expires_on: f.expires_on,
          owner_email: f.owner_email || null } });
        setError(null); onDone();
      } catch (e) { if (e instanceof ApiError) setError(e); }
    }}>
      <div className="sm:col-span-2"><ErrorBox error={error} /></div>
      <label className="block text-sm sm:col-span-2"><span className="font-medium">Why must this ship anyway?</span>
        <textarea name="reason" required minLength={10} maxLength={2000} rows={3}
          className="mt-1 block w-full rounded border border-line bg-white px-2.5 py-1.5 dark:border-line-d dark:bg-ink-2"
          placeholder="e.g. 1.0 is sunset on 31 Jan; all known clients are on 2.x" />
      </label>
      <Field label="Expires on" name="expires_on" type="date" required min={min} max={max} hint="At most 180 days. It stops applying after this date." />
      <Field label="Owner email (optional)" name="owner_email" type="email" hint="Defaults to you. Must be a member." />
      <div className="sm:col-span-2">
        <Button type="submit">Request exception</Button>
        <span className="ml-3 text-xs text-slate dark:text-slate-d">A different admin or owner must approve it.</span>
      </div>
    </form>
  );
}
