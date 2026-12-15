"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { Crumbs } from "@/components/shell";
import { Empty, ErrorBox, Mono, Panel, Skeleton, Status, label } from "@/components/ui";
import { fmtDate, useApi } from "@/lib/api";

interface Insights {
  range_days: number; runs: number; distinct_findings: number; open_findings: number; resolved_findings: number;
  median_days_to_resolve: number | null; flaky_occurrences_per_run: number; note: string;
  recurring: { project: string; finding_id: string; runs: number; open: boolean; classification: string; sdk_version: string;
    signature: string; first_seen: string; last_seen: string; latest_run: string }[];
  by_sdk_version: ({ sdk_version: string } & Record<string, number | string>)[];
}

const CLASSES = ["confirmed_regression", "existing_baseline_failure", "potential_behavioral_difference", "flaky",
  "environment_failure", "inconclusive", "intentional_change"];

function Stat({ name, value, hint }: { name: string; value: React.ReactNode; hint?: string }) {
  return (
    <div className="rounded-md border border-line bg-white px-4 py-3 dark:border-line-d dark:bg-ink-2">
      <p className="font-mono text-[0.6875rem] uppercase tracking-wider text-slate dark:text-slate-d">{name}</p>
      <p className="mt-1 font-display text-2xl font-semibold tabular">{value}</p>
      {hint ? <p className="text-xs text-slate dark:text-slate-d">{hint}</p> : null}
    </div>
  );
}

export default function InsightsPage() {
  const { org } = useParams<{ org: string }>();
  const [days, setDays] = useState(90);
  const { data, error, loading } = useApi<Insights>(`/organizations/${org}/insights?days=${days}`);

  return (
    <>
      <Crumbs items={[{ href: `/app/${org}`, label: "Overview" }, { label: "Insights" }]} />
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-display text-2xl font-semibold">Insights</h1>
          <p className="text-sm text-slate dark:text-slate-d">What keeps coming back, and how fast it gets fixed.</p>
        </div>
        <label className="text-sm">Period{" "}
          <select value={days} onChange={(e) => setDays(Number(e.target.value))}
            className="ml-1 rounded border border-line bg-white px-2 py-1 dark:border-line-d dark:bg-ink-2">
            {[30, 90, 180, 365].map((d) => <option key={d} value={d}>Last {d} days</option>)}
          </select>
        </label>
      </div>
      <ErrorBox error={error} />
      {loading && !data ? <Skeleton rows={6} /> : data && !data.runs ? <Empty title="No uploaded runs in this period" /> : data ? (
        <div className="space-y-6">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat name="Open findings" value={data.open_findings} hint="in each project's latest run" />
            <Stat name="Resolved" value={data.resolved_findings} />
            <Stat name="Median days to resolve" value={data.median_days_to_resolve ?? "—"} hint="first upload with it → first without it" />
            <Stat name="Flaky per run" value={data.flaky_occurrences_per_run} />
          </div>

          <Panel title="Recurring findings">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-slate dark:text-slate-d">
                  <tr><th className="py-1.5 font-medium">Finding</th><th className="font-medium">Classification</th><th className="font-medium">SDK</th>
                    <th className="font-medium">Seen in runs</th><th className="font-medium">First seen</th><th className="font-medium">Status</th></tr>
                </thead>
                <tbody>
                  {data.recurring.map((r) => (
                    <tr key={r.project + r.finding_id} className="border-t border-line align-top dark:border-line-d">
                      <td className="whitespace-nowrap py-2">
                        <Link className="font-mono hover:underline" href={`/app/${org}/runs/${r.latest_run}/findings/${r.finding_id}`}>{r.finding_id}</Link>
                        <div className="text-xs text-slate dark:text-slate-d">{r.project}</div></td>
                      <td><Status value={r.classification} /></td>
                      <td><Mono>{r.sdk_version}</Mono></td>
                      <td className="tabular">{r.runs}</td>
                      <td>{fmtDate(r.first_seen)}</td>
                      <td>{r.open ? <span className="font-medium">Open</span> : <span className="text-pass-text dark:text-pass-d">Resolved</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>

          <Panel title="Findings per SDK version">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-slate dark:text-slate-d">
                  <tr><th className="py-1.5 font-medium">SDK version</th>{CLASSES.map((c) => <th key={c} className="font-medium">{label(c)}</th>)}</tr>
                </thead>
                <tbody>
                  {data.by_sdk_version.map((v) => (
                    <tr key={v.sdk_version} className="border-t border-line dark:border-line-d">
                      <th scope="row" className="py-2 text-left font-mono font-medium">{v.sdk_version}</th>
                      {CLASSES.map((c) => <td key={c} className="tabular">{v[c] ?? 0}</td>)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-xs text-slate dark:text-slate-d">Counts finding occurrences across uploaded runs. {data.note}</p>
          </Panel>
        </div>
      ) : null}
    </>
  );
}
