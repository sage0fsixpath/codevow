"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { Crumbs } from "@/components/shell";
import { Trend } from "@/components/trend";
import { Empty, ErrorBox, Mono, Panel, Skeleton, Status } from "@/components/ui";
import { fmtDate, useApi } from "@/lib/api";
import type { RunRow } from "@/lib/types";

interface Dash {
  range_days: number;
  totals: { runs: number; by_decision: Record<string, number>; executions: number; active_runners: number; projects: number };
  open_findings: Record<string, number>;
  projects: { slug: string; name: string; latest: RunRow | null }[];
  trend: ({ date: string } & Record<string, number>)[];
  recent_findings: { project: string; run: string; id: string; classification: string; severity: string; sdk_version: string; signature: string }[];
}

function Stat({ label, value, note }: { label: string; value: React.ReactNode; note?: string }) {
  return (
    <div className="rounded-md border border-line bg-white px-4 py-3 dark:border-line-d dark:bg-ink-2">
      <p className="font-mono text-[0.6875rem] uppercase tracking-wider text-slate dark:text-slate-d">{label}</p>
      <p className="mt-1 font-display text-2xl font-semibold tabular">{value}</p>
      {note ? <p className="text-xs text-slate dark:text-slate-d">{note}</p> : null}
    </div>
  );
}

export default function Overview() {
  const { org } = useParams<{ org: string }>();
  const { data, error, loading } = useApi<Dash>(`/organizations/${org}/dashboard?days=30`);

  return (
    <>
      <Crumbs items={[{ label: "Overview" }]} />
      <h1 className="mb-6 font-display text-2xl font-semibold">Overview</h1>
      <ErrorBox error={error} />
      {loading && !data ? <Skeleton rows={6} /> : data && data.totals.runs === 0 && data.projects.every((p) => !p.latest) ? (
        <Empty title="No test runs yet">
          Results appear here after a runner uploads a run.{" "}
          <Link className="text-signal underline dark:text-signal-d" href={`/app/${org}/runners#run`}>Set up a runner</Link>.
        </Empty>
      ) : data ? (
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Runs, 30 days" value={data.totals.runs} />
            <Stat label="Blocked" value={data.totals.by_decision.block ?? 0} note="by release policy" />
            <Stat label="SDK executions" value={data.totals.executions.toLocaleString()} />
            <Stat label="Active runners" value={data.totals.active_runners} />
          </div>

          <div className="grid gap-6 lg:grid-cols-3">
            <Panel title="Decisions per day" className="lg:col-span-2">
              {data.trend.length ? <Trend days={data.trend} /> : <p className="text-sm">No runs in the last {data.range_days} days.</p>}
            </Panel>
            <Panel title="Open findings">
              <p className="mb-3 text-xs text-slate dark:text-slate-d">From the latest run of each project.</p>
              {Object.keys(data.open_findings).length ? (
                <ul className="space-y-2">
                  {Object.entries(data.open_findings).sort((a, b) => b[1] - a[1]).map(([k, v]) => (
                    <li key={k} className="flex items-center justify-between gap-2"><Status value={k} /><span className="font-mono tabular">{v}</span></li>
                  ))}
                </ul>
              ) : <p className="text-sm">None.</p>}
            </Panel>
          </div>

          <Panel title="Projects">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-slate dark:text-slate-d">
                <tr><th className="py-1.5 font-medium">Project</th><th className="font-medium">Latest decision</th><th className="font-medium">Release</th><th className="font-medium">When</th></tr>
              </thead>
              <tbody>
                {data.projects.map((p) => (
                  <tr key={p.slug} className="border-t border-line dark:border-line-d">
                    <td className="py-2"><Link className="font-medium hover:underline" href={`/app/${org}/runs?project=${p.slug}`}>{p.name}</Link></td>
                    <td>{p.latest ? <Link href={`/app/${org}/runs/${p.latest.id}`}><Status value={p.latest.decision} /></Link> : <span className="text-slate dark:text-slate-d">Not tested</span>}</td>
                    <td><Mono>{p.latest?.release ?? "—"}</Mono></td>
                    <td>{fmtDate(p.latest?.created_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>

          <Panel title="Findings in latest runs">
            {data.recent_findings.length ? (
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-slate dark:text-slate-d">
                  <tr><th className="py-1.5 font-medium">Finding</th><th className="font-medium">Classification</th><th className="font-medium">SDK</th><th className="font-medium">Signature</th></tr>
                </thead>
                <tbody>
                  {data.recent_findings.map((f) => (
                    <tr key={f.run + f.id} className="border-t border-line align-top dark:border-line-d">
                      <td className="py-2"><Link className="font-mono hover:underline" href={`/app/${org}/runs/${f.run}/findings/${f.id}`}>{f.id}</Link>
                        <div className="text-xs text-slate dark:text-slate-d">{f.project}</div></td>
                      <td><Status value={f.classification} /></td>
                      <td><Mono>{f.sdk_version}</Mono></td>
                      <td className="max-w-sm break-all"><Mono>{f.signature}</Mono></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : <p className="text-sm">No findings in the latest runs.</p>}
          </Panel>
        </div>
      ) : null}
    </>
  );
}
