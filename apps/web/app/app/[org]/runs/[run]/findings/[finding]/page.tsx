"use client";

import { Check, Copy } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { AIBlock, type AI, type Analysis } from "@/components/analysis";
import { ExceptionList, RequestException } from "@/components/exceptions";
import { useRole } from "@/components/session";
import { Crumbs } from "@/components/shell";
import { Button, ErrorBox, JsonBlock, Mono, Panel, Skeleton, Status } from "@/components/ui";
import { fmtDate, useApi } from "@/lib/api";
import type { Finding, Outcome, RunRow } from "@/lib/types";

interface FindingDetail {
  run: RunRow; finding: Finding; package: string; versions: string[];
  intelligence?: { analysis?: Analysis; ai?: AI };
  representative_case: { body: unknown; valid_under: Record<string, boolean>; outcomes: Record<string, Outcome> } | null;
  history: { id: string; run_id: string; release: string | null; created_at: string }[];
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const [done, setDone] = useState(false);
  return (
    <Button variant="quiet" onClick={async () => { await navigator.clipboard.writeText(text); setDone(true); setTimeout(() => setDone(false), 1500); }}>
      {done ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />} {done ? "Copied" : label}
    </Button>
  );
}

function outcomeText(o?: Outcome) {
  if (!o) return "—";
  if (o.kind === "ok") return JSON.stringify(o.observations);
  return o.error?.message ?? o.kind;
}

export default function FindingPage() {
  const { org, run, finding } = useParams<{ org: string; run: string; finding: string }>();
  const { data, error, loading } = useApi<FindingDetail>(`/organizations/${org}/runs/${run}/findings/${finding}`);
  const f = data?.finding;
  const reducedKeys = f?.reduced && typeof f.reduced === "object" ? Object.keys(f.reduced as object) : [];
  const testFile = f?.regression_test ? f.regression_test.split(/[\\/]/).pop() : "";
  const { can } = useRole(org);
  const [excKey, setExcKey] = useState(0);
  const [requesting, setRequesting] = useState(false);

  return (
    <>
      <Crumbs items={[{ href: `/app/${org}`, label: "Overview" }, { href: `/app/${org}/runs`, label: "Test runs" },
        { href: `/app/${org}/runs/${run}`, label: data?.run.run_id ?? "Run" }, { label: finding }]} />
      <ErrorBox error={error} />
      {loading && !data ? <Skeleton rows={8} /> : data && f ? (
        <div className="space-y-6">
          <header>
            <p className="font-mono text-sm text-slate dark:text-slate-d">{f.id} · {data.package}=={f.sdk_version}</p>
            <h1 className="mt-1 font-display text-2xl font-semibold"><Status value={f.classification} /> <span className="ml-1 align-middle break-all">{f.signature}</span></h1>
            <p className="mt-3 max-w-3xl text-sm leading-relaxed">{f.explanation}</p>
            {f.exception_reason ? <p className="mt-2 text-sm text-slate dark:text-slate-d">Exception: {f.exception_reason}</p> : null}
          </header>

          <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-4">
            {[["Severity", f.severity], ["Cause", f.cause || "—"], ["Affected cases", f.case_ids.length],
              ["Reproducible", f.reproducible === null ? "—" : f.reproducible ? `Yes (${f.repeat_signatures.length} repeats)` : "No"]].map(([k, v]) => (
              <div key={String(k)}><dt className="font-mono text-[0.6875rem] uppercase tracking-wider text-slate dark:text-slate-d">{k}</dt><dd className="mt-0.5">{v}</dd></div>
            ))}
          </dl>

          {data.intelligence?.analysis?.triggers[f.id] ? (
            <Panel title="Why this response is new">
              {data.intelligence.analysis.triggers[f.id].length ? (
                <ul className="space-y-1 text-sm">
                  {data.intelligence.analysis.triggers[f.id].map((t) => (
                    <li key={t.path}><Mono>{t.path}</Mono>: {t.problem}</li>
                  ))}
                  <li className="text-xs text-slate dark:text-slate-d">Where the failing response leaves what the baseline contract allowed.</li>
                </ul>
              ) : <p className="text-sm">The baseline contract already allowed this response: the failure is not caused by the contract change.</p>}
            </Panel>
          ) : null}
          {data.intelligence?.ai ? <AIBlock ai={data.intelligence.ai} finding={f.id} /> : null}

          <div className="grid gap-6 lg:grid-cols-2">
            <Panel title="Original failing response">
              {data.representative_case ? <JsonBlock value={data.representative_case.body} highlight={reducedKeys} />
                : <p className="text-sm">Not uploaded (the runner kept cases local).</p>}
              <p className="mt-2 text-xs text-slate dark:text-slate-d">Highlighted fields survived reduction.</p>
            </Panel>
            <Panel title="Reduced response">
              {f.reduced !== null && f.reduced !== undefined ? (
                <>
                  <JsonBlock value={f.reduced} />
                  <p className="mt-2 text-xs text-slate dark:text-slate-d">
                    Smallest reproducer found in {f.reduction.executions ?? 0} executions ({f.reduction.steps ?? 0} steps)
                    {f.reduction.budget_exhausted ? ", budget exhausted" : ""}; valid under the {f.reduction.valid_under} contract. Not proven minimal.
                  </p>
                </>
              ) : <p className="text-sm">No reduction: the finding was not reproducible or not a failure.</p>}
            </Panel>
          </div>

          <Panel title="Behaviour per SDK version">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-slate dark:text-slate-d">
                  <tr><th className="py-1.5 font-medium">SDK version</th><th className="font-medium">Original</th><th className="font-medium">Detail</th><th className="font-medium">Reduced</th></tr>
                </thead>
                <tbody>
                  {data.versions.map((v) => {
                    const o = data.representative_case?.outcomes[v];
                    const ro = f.reduced_outcomes[v];
                    return (
                      <tr key={v} className="border-t border-line align-top dark:border-line-d">
                        <td className="py-2 font-mono">{v}</td>
                        <td>{o ? <Status value={o.kind} /> : "—"}</td>
                        <td className="max-w-md py-2"><pre className="max-h-40 overflow-auto whitespace-pre-wrap break-all font-mono text-xs">{outcomeText(o)}</pre></td>
                        <td>{ro ? <Status value={ro.kind} /> : "—"}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </Panel>

          <div className="grid gap-6 lg:grid-cols-2">
            <Panel title="Regression test">
              {f.regression_test ? (
                <div className="space-y-3 text-sm">
                  <p><Mono>{testFile}</Mono> was written on the runner and checked:</p>
                  <ul className="space-y-1">
                    {Object.entries(f.regression_verification).map(([v, passed]) => (
                      <li key={v} className="flex items-center gap-2"><Mono>{v}</Mono><Status value={passed ? "ok" : "error"} /></li>
                    ))}
                  </ul>
                  <p className="text-xs text-slate dark:text-slate-d">
                    {f.regression_reproduces ? "The test fails exactly where the reduced response failed." : "The test result does not match the observed outcomes; inspect it before relying on it."}
                  </p>
                  <div className="flex flex-wrap gap-2">
                    <CopyButton label="Copy rerun command" text={`python -I ${testFile}`} />
                    <CopyButton label="Copy reduced response" text={JSON.stringify(f.reduced, null, 2)} />
                  </div>
                </div>
              ) : <p className="text-sm">No regression test for this classification.</p>}
            </Panel>
            <Panel title="History in this project">
              <ul className="space-y-1 text-sm">
                {data.history.map((h) => (
                  <li key={h.id} className="flex justify-between gap-2">
                    <Link className="font-mono text-xs hover:underline" href={`/app/${org}/runs/${h.id}`}>{h.run_id}</Link>
                    <span className="text-slate dark:text-slate-d">{h.release ?? "no release"} · {fmtDate(h.created_at)}</span>
                  </li>
                ))}
              </ul>
              <p className="mt-2 text-xs text-slate dark:text-slate-d">First seen {fmtDate(data.history[0]?.created_at)} · seen in {data.history.length} run(s).</p>
            </Panel>
          </div>

          <Panel title="Exceptions for this finding" action={can("write") && !requesting
            ? <Button variant="quiet" onClick={() => setRequesting(true)}>Request exception</Button> : null}>
            {requesting ? (
              <div className="mb-4 border-b border-line pb-4 dark:border-line-d">
                <RequestException org={org} project={data.run.project} finding={f.id} sdkVersion={f.sdk_version}
                  onDone={() => { setRequesting(false); setExcKey((k) => k + 1); }} />
              </div>
            ) : null}
            <ExceptionList key={excKey} org={org} project={data.run.project} finding={f.id} />
          </Panel>

          <p className="text-xs text-slate dark:text-slate-d">Planned for this page: assigning an owner, comments and linked issues.</p>
        </div>
      ) : null}
    </>
  );
}
