"use client";

import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { Crumbs } from "@/components/shell";
import { SsoSettings } from "@/components/sso";
import { useRole, useSession } from "@/components/session";
import { Button, ErrorBox, Field, Panel, Skeleton } from "@/components/ui";
import { api, ApiError, useApi } from "@/lib/api";

export default function Settings() {
  const { org } = useParams<{ org: string }>();
  const router = useRouter();
  const { reload: reloadMe } = useSession();
  const { can } = useRole(org);
  const info = useApi<{ name: string }>(`/organizations/${org}`);
  const usage = useApi<{ retention_days: number | null }>(`/organizations/${org}/usage`);
  const [error, setError] = useState<ApiError | null>(null);
  const [saved, setSaved] = useState("");

  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    const body = f.retention_days ? { name: f.name, retention_days: Number(f.retention_days) } : { name: f.name, clear_retention: true };
    try { await api(`/organizations/${org}`, { method: "PATCH", body }); setError(null); setSaved("Saved."); reloadMe(); usage.reload(); }
    catch (err) { if (err instanceof ApiError) { setError(err); setSaved(""); } }
  }

  async function exportData() {
    const res = await fetch(`/api/v1/organizations/${org}/export`, { credentials: "same-origin" });
    if (!res.ok) { setError(new ApiError(res.status, "export_failed", "Only owners can export organization data.")); return; }
    const url = URL.createObjectURL(await res.blob());
    const a = Object.assign(document.createElement("a"), { href: url, download: `codevow-${org}-export.json` });
    a.click();
    URL.revokeObjectURL(url);
  }

  async function deleteOrg() {
    const typed = prompt(`This permanently deletes ${org}: projects, runs, runners, exceptions and audit history. It cannot be undone.\n\nType the organization slug to confirm:`);
    if (typed === null) return;
    try { await api(`/organizations/${org}`, { method: "DELETE", body: { confirm: typed } }); await reloadMe(); router.replace("/app"); }
    catch (err) { if (err instanceof ApiError) setError(err); }
  }

  if (!can("manage")) {
    return (<><Crumbs items={[{ href: `/app/${org}`, label: "Overview" }, { label: "Settings" }]} />
      <p className="text-sm">Only owners and admins can change organization settings.</p></>);
  }
  return (
    <>
      <Crumbs items={[{ href: `/app/${org}`, label: "Overview" }, { label: "Settings" }]} />
      <h1 className="mb-4 font-display text-2xl font-semibold">Settings</h1>
      <div className="space-y-6">
        <ErrorBox error={error} />
        <Panel title="Organization">
          {info.loading || usage.loading ? <Skeleton /> : (
            <form onSubmit={save} className="grid gap-4 sm:grid-cols-2">
              <Field label="Name" name="name" defaultValue={info.data?.name} required />
              <Field label="Keep results for (days)" name="retention_days" type="number" min={7} max={3650}
                defaultValue={usage.data?.retention_days ?? ""} hint="Empty keeps results until deleted (or the plan limit). Older runs are deleted daily." />
              <div className="flex items-center gap-3"><Button type="submit">Save changes</Button><span role="status" className="text-sm">{saved}</span></div>
            </form>
          )}
        </Panel>

        <SsoSettings org={org} />

        <Panel title="Your data">
          <p className="text-sm">Download everything this organization stores: members, projects, every uploaded run, exceptions and the audit log, as JSON.</p>
          <Button variant="quiet" className="mt-3" onClick={exportData} disabled={!can("owner")}>Download export</Button>
          {!can("owner") ? <p className="mt-1 text-xs text-slate dark:text-slate-d">Only owners can export.</p> : null}
        </Panel>

        {can("owner") ? (
          <Panel title="Delete organization">
            <p className="text-sm">Deletes the organization and all its data immediately. Download an export first if you need a copy.</p>
            <Button variant="danger" className="mt-3" onClick={deleteOrg}>Delete this organization</Button>
          </Panel>
        ) : null}
      </div>
    </>
  );
}
