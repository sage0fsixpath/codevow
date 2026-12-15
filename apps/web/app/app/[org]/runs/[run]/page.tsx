"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { Crumbs } from "@/components/shell";
import { ErrorBox, Mono, Panel, Skeleton, Status } from "@/components/ui";
import { fmtDate, useApi } from "@/lib/api";
import type { Finding, RunRow } from "@/lib/types";

type Cell = { ok: number; error: number; other: number };
interface RunDetail extends RunRow {
  results: {
    operation: string; package: string; seed: number; matrix: Record<string, Record<string, Cell>>;
    findings: Finding[]; limitations: string[];
    environments: { sdk_version: string; status: string; runtime: string; source_kind: string; artifact_sha256: string; error: string }[];
    contracts: Record<string, { path: string; kind: string; sha256: string; unsupported: string[] }>;
    policy_evaluation?: { decision: string; policy_version: number; blocking: string[]; review: string[]; inconclusive: string[];
      exceptions_applied: { finding: string; owner: string; reason: string; expires: string }[];
      exceptions_expired: { finding: string; owner: string; expired: string }[] };
    baseline_comparison?: { of: string; new: string[]; resolved: string[]; persisting: string[] };
  };
}

const GROUPS = [
  ["both", "Valid under both contracts"],
  ["baseline_only", "Baseline contract only"],
  ["candidate_only", "Candidate contract only"],
] as const;

function MatrixCell({ cell }: { cell?: Cell }) {
  if (!cell) return <td className="px-3 py-2 text-slate dark:text-slate-d">No cases</td>;
  const total = cell.ok + cell.error + cell.other;
  const worst = cell.error ? "error" : cell.other ? "timeout" : "ok";
  return (
    <td className="px-3 py-2">
      <div className="flex items-center gap-2">
        <Status value={worst} compact />
        <span className="font-mono text-xs tabular">
          {cell.ok}/{total} passed{cell.error ? `, ${cell.error} failed` : ""}{cell.other ? `, ${cell.other} inconclusive` : ""}
        </span>
      </div>
    </td>
  );
}

export default function RunPage() {
  const { org, run } = useParams<{ org: string; run: string }>();
  const { data, error, loading } = useApi<RunDetail>(`/organizations/${org}/runs/${run}`);
  const r = data?.results;

  return (
    <>
      <Crumbs items={[{ href: `/app/${org}`, label: "Overview" }, { href: `/app/${org}/runs`, label: "Test runs" }, { label: data?.run_id ?? "Run" }]} />
      <ErrorBox error={error} />
      {loading && !data ? <Skeleton rows={8} /> : data && r ? (
        <div className="space-y-6">
          <header className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h1 className="font-display text-2xl font-semibold">{data.project}: <Mono className="text-xl">{r.operation}</Mono></h1>
              <p className="mt-1 text-sm text-slate dark:text-slate-d">
                Run <Mono>{data.run_id}</Mono> · {r.package} · seed {r.seed} · uploaded {fmtDate(data.created_at)}
                {data.release ? <> · release <Mono>{data.release}</Mono></> : null}
                {data.commit ? <> · commit <Mono>{data.commit.slice(0, 10)}</Mono></> : null}
              </p>
            </div>
            <div className="text-right">
              <Status value={data.decision} />
              <p className="mt-1 text-xs text-slate dark:text-slate-d">{data.summary.cases} cases · {data.summary.executions} executions</p>
            </div>
          </header>

          <Panel title="Compatibility matrix">
            <p className="mb-3 text-sm text-slate dark:text-slate-d">
              Rows are SDK versions. Columns group the generated responses by which contract allows them. Each count is an actual execution.
            </p>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-slate dark:text-slate-d">
                  <tr><th className="px-3 py-1.5 font-medium">SDK version</th>{GROUPS.map(([, l]) => <th key={l} className="px-3 font-medium">{l}</th>)}</tr>
                </thead>
                <tbody>
                  {r.environments.map((e) => (
                    <tr key={e.sdk_version} className="border-t border-line dark:border-line-d">
                      <th scope="row" className="px-3 py-2 text-left font-mono text-sm font-medium">{e.sdk_version}</th>
                      {e.status !== "ready" ? (
                        <td colSpan={3} className="px-3 py-2"><Status value="environment_failure" /> <span className="ml-2 text-xs">{e.status}: not tested</span></td>
                      ) : GROUPS.map(([g]) => <MatrixCell key={g} cell={r.matrix[e.sdk_version]?.[g]} />)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>

          <Panel title={`Findings (${r.findings.length})`}>
            {r.findings.length ? (
              <div className="overflow-x-auto"><table className="w-full text-sm">
                <thead className="text-left text-xs text-slate dark:text-slate-d">
                  <tr><th className="py-1.5 font-medium">Finding</th><th className="font-medium">Classification</th><th className="font-medium">SDK</th>
                    <th className="font-medium">Signature</th><th className="font-medium">Cases</th><th className="font-medium">Reproducible</th></tr>
                </thead>
                <tbody>
                  {r.findings.map((f) => (
                    <tr key={f.id} className="border-t border-line align-top dark:border-line-d">
                      <td className="whitespace-nowrap py-2"><Link className="font-mono hover:underline" href={`/app/${org}/runs/${run}/findings/${f.id}`}>{f.id}</Link></td>
                      <td><Status value={f.classification} />
                        {r.policy_evaluation?.blocking.includes(f.id) ? <div className="mt-1 text-xs font-medium text-fail-text dark:text-fail-d">Blocks release</div> : null}
                        {f.exception_reason ? <div className="mt-1 text-xs text-slate dark:text-slate-d">Exception: {f.exception_reason}</div> : null}</td>
                      <td><Mono>{f.sdk_version}</Mono></td>
                      <td className="max-w-xs break-all"><Mono>{f.signature}</Mono></td>
                      <td className="tabular">{f.case_ids.length}</td>
                      <td>{f.reproducible === null ? "—" : f.reproducible ? "Yes" : "No"}</td>
                    </tr>
                  ))}
                </tbody>
              </table></div>
            ) : <p className="text-sm">No findings under the tested conditions. This is not a guarantee of compatibility.</p>}
          </Panel>

          {r.policy_evaluation ? (
            <Panel title="Release policy">
              <p className="text-sm">Policy v{r.policy_evaluation.policy_version}: <Status value={r.policy_evaluation.decision} /></p>
              <ul className="mt-2 space-y-1 text-sm">
                {r.policy_evaluation.exceptions_applied.map((x) => (
                  <li key={x.finding}><Mono>{x.finding}</Mono> waived by {x.owner} until {x.expires}: {x.reason}</li>
                ))}
                {r.policy_evaluation.exceptions_expired.map((x) => (
                  <li key={x.finding} className="text-fail-text dark:text-fail-d"><Mono>{x.finding}</Mono>: exception by {x.owner} expired {x.expired}; it no longer applies</li>
                ))}
              </ul>
              {r.baseline_comparison ? (
                <p className="mt-2 text-sm">Compared with base run <Mono>{r.baseline_comparison.of}</Mono>: {r.baseline_comparison.new.length} new,
                  {" "}{r.baseline_comparison.resolved.length} resolved, {r.baseline_comparison.persisting.length} persisting.</p>
              ) : null}
            </Panel>
          ) : null}

          <div className="grid gap-6 lg:grid-cols-2">
            <Panel title="Environments">
              <ul className="space-y-2 text-sm">
                {r.environments.map((e) => (
                  <li key={e.sdk_version}>
                    <Mono>{r.package}=={e.sdk_version}</Mono> · {e.runtime} · {e.source_kind} · sha256 <Mono>{e.artifact_sha256.slice(0, 12) || "—"}</Mono>
                    {e.error ? <pre className="mt-1 max-h-32 overflow-auto text-xs text-fail-text dark:text-fail-d">{e.error}</pre> : null}
                  </li>
                ))}
              </ul>
            </Panel>
            <Panel title="Contracts">
              <ul className="space-y-2 text-sm">
                {Object.entries(r.contracts).map(([role, c]) => (
                  <li key={role}><span className="font-medium capitalize">{role}</span>: <Mono>{c.path.split(/[\\/]/).pop()}</Mono> · {c.kind} · sha256 <Mono>{c.sha256.slice(0, 12)}</Mono>
                    {c.unsupported.length ? <div className="text-xs text-warn-text dark:text-warn-d">{c.unsupported.length} construct(s) not targeted by the generator</div> : null}</li>
                ))}
              </ul>
            </Panel>
          </div>

          <Panel title="Limitations">
            <ul className="list-disc space-y-1 pl-5 text-sm">{r.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
          </Panel>
        </div>
      ) : null}
    </>
  );
}
