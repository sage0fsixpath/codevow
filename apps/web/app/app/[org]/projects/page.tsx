"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Crumbs } from "@/components/shell";
import { useSession } from "@/components/session";
import { Button, Empty, ErrorBox, Field, Mono, Panel, Skeleton } from "@/components/ui";
import { api, ApiError, fmtDate, useApi } from "@/lib/api";

export default function Projects() {
  const { org } = useParams<{ org: string }>();
  const { me } = useSession();
  const role = me.organizations.find((o) => o.slug === org)?.role;
  const canWrite = role === "owner" || role === "admin" || role === "developer";
  const canManage = role === "owner" || role === "admin";

  async function remove(slug: string) {
    const typed = prompt(`Delete project ${slug} with all its runs, findings and exceptions? This cannot be undone.\n\nType the project slug to confirm:`);
    if (typed === null) return;
    try { await api(`/organizations/${org}/projects/${slug}`, { method: "DELETE", body: { confirm: typed } }); setFormError(null); reload(); }
    catch (err) { if (err instanceof ApiError) setFormError(err); }
  }
  const { data, error, loading, reload } = useApi<{ items: { slug: string; name: string; created_at: string }[] }>(`/organizations/${org}/projects`);
  const [formError, setFormError] = useState<ApiError | null>(null);

  async function create(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    try {
      await api(`/organizations/${org}/projects`, { method: "POST", body: Object.fromEntries(new FormData(form)) });
      form.reset(); setFormError(null); reload();
    } catch (err) { if (err instanceof ApiError) setFormError(err); }
  }

  return (
    <>
      <Crumbs items={[{ href: `/app/${org}`, label: "Overview" }, { label: "Projects" }]} />
      <h1 className="mb-4 font-display text-2xl font-semibold">Projects</h1>
      <p className="mb-4 max-w-2xl text-sm text-slate dark:text-slate-d">
        A project is one API and its SDK. Its slug is what <Mono>codevow upload --project</Mono> refers to.
      </p>
      <ErrorBox error={error} />
      {loading && !data ? <Skeleton /> : data?.items.length ? (
        <ul className="divide-y divide-line rounded-md border border-line bg-white dark:divide-line-d dark:border-line-d dark:bg-ink-2">
          {data.items.map((p) => (
            <li key={p.slug} className="flex flex-wrap items-center justify-between gap-2 px-4 py-3">
              <div><p className="font-medium">{p.name}</p><p className="font-mono text-xs text-slate dark:text-slate-d">{p.slug} · created {fmtDate(p.created_at)}</p></div>
              <div className="flex gap-4 text-sm">
                <Link className="text-signal underline dark:text-signal-d" href={`/app/${org}/runs?project=${p.slug}`}>Test runs</Link>
                <Link className="text-signal underline dark:text-signal-d" href={`/app/${org}/releases?project=${p.slug}`}>Releases</Link>
                {canManage ? <button className="text-fail-text underline dark:text-fail-d" onClick={() => remove(p.slug)}>Delete</button> : null}
              </div>
            </li>
          ))}
        </ul>
      ) : <Empty title="No projects yet">{canWrite ? "Create the first one below." : "Ask a developer or admin to create one."}</Empty>}

      {canWrite ? (
        <Panel title="New project" className="mt-6">
          <form onSubmit={create} className="grid gap-4 sm:grid-cols-3">
            <div className="sm:col-span-3"><ErrorBox error={formError} /></div>
            <Field label="Name" name="name" required placeholder="Payments API" />
            <Field label="Slug" name="slug" required placeholder="payments" hint="Used by the CLI." />
            <div className="self-end"><Button type="submit">Create project</Button></div>
          </form>
        </Panel>
      ) : null}
    </>
  );
}
