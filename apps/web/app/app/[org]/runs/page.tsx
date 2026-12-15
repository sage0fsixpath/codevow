"use client";

import Link from "next/link";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense } from "react";
import { Crumbs } from "@/components/shell";
import { Button, Empty, ErrorBox, Mono, Skeleton, Status, label } from "@/components/ui";
import { fmtDate, useApi } from "@/lib/api";
import type { Paged, RunRow } from "@/lib/types";

const DECISIONS = ["block", "review_required", "insufficient_evidence", "safe_under_tested_conditions"];
const PAGE = 25;

function Runs() {
  const { org } = useParams<{ org: string }>();
  const params = useSearchParams();
  const router = useRouter();
  const path = usePathname();
  const project = params.get("project") ?? "";
  const decision = params.get("decision") ?? "";
  const offset = Number(params.get("offset") ?? 0) || 0;
  const projects = useApi<{ items: { slug: string; name: string }[] }>(`/organizations/${org}/projects`);
  const q = new URLSearchParams({ limit: String(PAGE), offset: String(offset) });
  if (project) q.set("project", project);
  if (decision) q.set("decision", decision);
  const { data, error, loading } = useApi<Paged<RunRow>>(`/organizations/${org}/runs?${q}`);

  // Filters live in the URL so every view can be linked.
  const set = (k: string, v: string) => {
    const n = new URLSearchParams(params);
    if (v) n.set(k, v); else n.delete(k);
    if (k !== "offset") n.delete("offset");
    router.replace(`${path}?${n}`);
  };

  return (
    <>
      <Crumbs items={[{ href: `/app/${org}`, label: "Overview" }, { label: "Test runs" }]} />
      <h1 className="mb-4 font-display text-2xl font-semibold">Test runs</h1>
      <div className="mb-4 flex flex-wrap gap-3 text-sm">
        <label>Project{" "}
          <select value={project} onChange={(e) => set("project", e.target.value)}
            className="ml-1 rounded border border-line bg-white px-2 py-1 dark:border-line-d dark:bg-ink-2">
            <option value="">All</option>
            {projects.data?.items.map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}
          </select>
        </label>
        <label>Decision{" "}
          <select value={decision} onChange={(e) => set("decision", e.target.value)}
            className="ml-1 rounded border border-line bg-white px-2 py-1 dark:border-line-d dark:bg-ink-2">
            <option value="">All</option>
            {DECISIONS.map((d) => <option key={d} value={d}>{label(d)}</option>)}
          </select>
        </label>
      </div>
      <ErrorBox error={error} />
      {loading && !data ? <Skeleton rows={6} /> : data && data.items.length === 0 ? (
        <Empty title="No runs match these filters">
          Upload a run with <Mono>codevow upload</Mono>. <Link className="underline" href={`/app/${org}/runners#run`}>How</Link>
        </Empty>
      ) : data ? (
        <>
          <div className="overflow-x-auto rounded-md border border-line bg-white dark:border-line-d dark:bg-ink-2">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-slate dark:text-slate-d">
                <tr><th className="px-4 py-2 font-medium">Run</th><th className="font-medium">Project</th><th className="font-medium">Decision</th>
                  <th className="font-medium">Release</th><th className="font-medium">Cases</th><th className="font-medium">Findings</th><th className="pr-4 font-medium">Uploaded</th></tr>
              </thead>
              <tbody>
                {data.items.map((r) => (
                  <tr key={r.id} className="border-t border-line hover:bg-ink/[0.02] dark:border-line-d dark:hover:bg-white/[0.02]">
                    <td className="px-4 py-2"><Link className="font-mono text-xs hover:underline" href={`/app/${org}/runs/${r.id}`}>{r.run_id}</Link></td>
                    <td>{r.project}</td>
                    <td><Status value={r.decision} /></td>
                    <td><Mono>{r.release ?? "—"}</Mono></td>
                    <td className="tabular">{r.summary.cases}</td>
                    <td className="tabular">{Object.values(r.summary.by_classification ?? {}).reduce((a, b) => a + b, 0)}</td>
                    <td className="pr-4">{fmtDate(r.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex items-center gap-3 text-sm">
            <span className="text-slate dark:text-slate-d">{offset + 1}–{offset + data.items.length} of {data.total}</span>
            <Button variant="quiet" disabled={offset === 0} onClick={() => set("offset", String(Math.max(0, offset - PAGE)))}>Previous</Button>
            <Button variant="quiet" disabled={offset + PAGE >= data.total} onClick={() => set("offset", String(offset + PAGE))}>Next</Button>
          </div>
        </>
      ) : null}
    </>
  );
}

export default function Page() {
  return <Suspense><Runs /></Suspense>;
}
