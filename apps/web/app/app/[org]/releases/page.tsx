"use client";

import Link from "next/link";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { Crumbs } from "@/components/shell";
import { Empty, ErrorBox, Mono, Skeleton, Status } from "@/components/ui";
import { fmtDate, useApi } from "@/lib/api";
import type { RunRow } from "@/lib/types";

interface Release extends RunRow {
  versions: string[]; contract_sha256: Record<string, string>;
  policy: { exceptions_applied: unknown[]; exceptions_expired: unknown[] } | null;
  compared_to_previous: { new: string[]; resolved: string[]; persisting: string[] } | null;
}

function Releases() {
  const { org } = useParams<{ org: string }>();
  const params = useSearchParams();
  const router = useRouter();
  const projects = useApi<{ items: { slug: string; name: string }[] }>(`/organizations/${org}/projects`);
  const project = params.get("project") ?? projects.data?.items[0]?.slug ?? "";
  const { data, error, loading } = useApi<{ items: Release[] }>(project ? `/organizations/${org}/releases?project=${project}` : null);

  return (
    <>
      <Crumbs items={[{ href: `/app/${org}`, label: "Overview" }, { label: "Releases" }]} />
      <h1 className="mb-1 font-display text-2xl font-semibold">Releases</h1>
      <p className="mb-4 text-sm text-slate dark:text-slate-d">
        Runs uploaded with <Mono>--release</Mono>, latest run per release, each compared with the release before it.
      </p>
      {projects.data?.items.length ? (
        <label className="mb-4 block text-sm">Project{" "}
          <select value={project} onChange={(e) => router.replace(`?project=${e.target.value}`)}
            className="ml-1 rounded border border-line bg-white px-2 py-1 dark:border-line-d dark:bg-ink-2">
            {projects.data.items.map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}
          </select>
        </label>
      ) : null}
      <ErrorBox error={error ?? projects.error} />
      {projects.data && !projects.data.items.length ? <Empty title="No projects yet">Create a project first.</Empty>
        : loading && !data ? <Skeleton rows={4} /> : data && !data.items.length ? (
          <Empty title="No releases recorded">Upload a run with <Mono>codevow upload RUN_DIR --project {project} --release v1.2.3</Mono>.</Empty>
        ) : (
          <ol className="space-y-3">
            {data?.items.map((r) => (
              <li key={r.id} className="rounded-md border border-line bg-white p-4 dark:border-line-d dark:bg-ink-2">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div className="flex items-center gap-3">
                    <h2 className="font-mono text-lg font-medium">{r.release}</h2>
                    <Status value={r.decision} />
                  </div>
                  <Link className="text-sm text-signal underline dark:text-signal-d" href={`/app/${org}/runs/${r.id}`}>Open run</Link>
                </div>
                <p className="mt-1 text-sm text-slate dark:text-slate-d">
                  SDK versions {r.versions.join(", ")} · {r.summary.cases} cases · {fmtDate(r.created_at)}
                  {r.commit ? <> · commit <Mono>{r.commit.slice(0, 10)}</Mono></> : null}
                  {Object.entries(r.contract_sha256).map(([k, v]) => <span key={k}> · {k} contract <Mono>{v.slice(0, 8)}</Mono></span>)}
                </p>
                {r.compared_to_previous ? (
                  <p className="mt-2 text-sm">
                    Versus previous release: <strong className="text-fail-text dark:text-fail-d">{r.compared_to_previous.new.length} new</strong>,{" "}
                    <strong className="text-pass-text dark:text-pass-d">{r.compared_to_previous.resolved.length} resolved</strong>,{" "}
                    {r.compared_to_previous.persisting.length} persisting
                    {r.compared_to_previous.new.length ? <> ({r.compared_to_previous.new.map((id) => <Mono key={id} className="mr-1">{id}</Mono>)})</> : null}
                  </p>
                ) : <p className="mt-2 text-sm text-slate dark:text-slate-d">First recorded release.</p>}
                {r.policy?.exceptions_applied.length ? <p className="text-xs text-slate dark:text-slate-d">{r.policy.exceptions_applied.length} policy exception(s) applied.</p> : null}
              </li>
            ))}
          </ol>
        )}
    </>
  );
}

export default function Page() {
  return <Suspense><Releases /></Suspense>;
}
