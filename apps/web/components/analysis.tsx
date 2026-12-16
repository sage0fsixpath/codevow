import { Bot } from "lucide-react";
import { Mono } from "./ui";

export interface Change { path: string; kind: string; risk: string; detail: string; exercised: boolean | null;
  failing_findings?: string[]; contradicted_by_execution?: boolean }
export interface RootCause { cause: string; versions: Record<string, number>; findings: string[]; classifications: string[] }
export interface Analysis {
  root_causes?: RootCause[];
  contract_changes: Change[];
  unexercised_risky_changes: Change[];
  triggers: Record<string, { path: string; problem: string }[]>;
  groups: { sdk_version: string; finding: string; combines: string[]; note: string }[];
  priority: { formula: string; experimental: boolean; order: { finding: string; score: number }[] };
}
export interface AI {
  label: string; provider: string; model: string; generated_at: string; audience: string; summary: string;
  findings: { id: string; likely_cause: string; suggested_fix: string; confidence: string }[];
  suggested_tests: { description: string; example_response: unknown; valid_under_candidate: boolean | null }[];
}

export function RootCauses({ analysis }: { analysis: Analysis }) {
  const rows = analysis.root_causes ?? [];
  if (!rows.length) return null;
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-slate dark:text-slate-d">
          <tr><th className="py-1.5 font-medium">Cause</th><th className="font-medium">Affected SDK versions (cases)</th><th className="font-medium">Findings</th></tr>
        </thead>
        <tbody>
          {rows.slice(0, 30).map((r) => (
            <tr key={r.cause} className="border-t border-line align-top dark:border-line-d">
              <td className="max-w-md break-all py-2"><Mono>{r.cause}</Mono></td>
              <td>{Object.entries(r.versions).map(([v, n]) => <span key={v} className="mr-3 whitespace-nowrap"><Mono>{v}</Mono> ({n})</span>)}</td>
              <td className="tabular">{r.findings.length}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {rows.length > 30 ? <p className="mt-1 text-xs text-slate dark:text-slate-d">{rows.length - 30} more in the run's results.</p> : null}
    </div>
  );
}

export function ContractChanges({ analysis }: { analysis: Analysis }) {
  if (!analysis.contract_changes.length) return <p className="text-sm">The response schemas do not differ.</p>;
  return (
    <div className="space-y-3">
      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-xs text-slate dark:text-slate-d">
            <tr><th className="py-1.5 font-medium">Field</th><th className="font-medium">Change</th>
              <th className="font-medium">Risk for clients</th><th className="font-medium">Exercised by this run</th></tr>
          </thead>
          <tbody>
            {analysis.contract_changes.map((c, i) => (
              <tr key={i} className="border-t border-line align-top dark:border-line-d">
                <td className="py-2"><Mono>{c.path}</Mono></td>
                <td>{c.kind.replaceAll("_", " ")}<div className="text-xs text-slate dark:text-slate-d">{c.detail}</div></td>
                <td>{c.risk === "may_break_clients" ? "May break clients" : "Usually safe"}
                  {c.contradicted_by_execution ? (
                    <div className="text-xs font-medium text-fail-text dark:text-fail-d">but execution found failures here: {c.failing_findings?.join(", ")}</div>
                  ) : null}</td>
                <td>{c.exercised === null ? <span className="text-slate dark:text-slate-d">n/a</span>
                  : c.exercised ? <span className="text-pass-text dark:text-pass-d">Yes</span>
                    : <span className="font-medium text-fail-text dark:text-fail-d">No</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {analysis.unexercised_risky_changes.length ? (
        <p role="alert" className="text-sm text-fail-text dark:text-fail-d">
          {analysis.unexercised_risky_changes.length} risky change(s) were never exercised, so this run says nothing about them.
          Raise <Mono>max_cases</Mono> or add <Mono>examples</Mono> for those fields.
        </p>
      ) : null}
      {analysis.groups.map((g) => <p key={g.finding} className="text-sm">Related: {g.note}</p>)}
      <p className="text-xs text-slate dark:text-slate-d">Computed from the two contracts and the observed results; no model involved.</p>
    </div>
  );
}

/** Model output is always shown apart from evidence, with its label, and never as a verdict. */
export function AIBlock({ ai, finding }: { ai: AI; finding?: string }) {
  const items = finding ? ai.findings.filter((f) => f.id === finding) : ai.findings;
  if (finding && !items.length) return null;
  return (
    <section aria-label="AI-generated hypotheses" className="rounded-md border border-dashed border-warn/60 bg-warn/5 p-4 text-sm">
      <p className="flex items-center gap-2 font-medium"><Bot size={16} aria-hidden /> AI-generated hypotheses, not verified</p>
      <p className="mt-1 text-xs text-slate dark:text-slate-d">{ai.label} · {ai.model} via {ai.provider} · {ai.generated_at}</p>
      {!finding && ai.summary ? <p className="mt-3 leading-relaxed">{ai.summary}</p> : null}
      <ul className="mt-3 space-y-2">
        {items.map((f) => (
          <li key={f.id}>
            {!finding ? <Mono>{f.id}</Mono> : null} <span className="text-xs text-slate dark:text-slate-d">({f.confidence} confidence)</span>
            <div>Likely cause: {f.likely_cause}</div>
            <div>Suggested fix: {f.suggested_fix}</div>
          </li>
        ))}
      </ul>
      {!finding && ai.suggested_tests.length ? (
        <div className="mt-3">
          <p className="font-medium">Suggested extra cases</p>
          <ul className="mt-1 list-disc pl-5">
            {ai.suggested_tests.map((t, i) => (
              <li key={i}>{t.description}{" "}
                <span className="text-xs">({t.valid_under_candidate === null ? "not checked" : t.valid_under_candidate
                  ? "valid under the candidate contract" : "not valid under the candidate contract"})</span></li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}
