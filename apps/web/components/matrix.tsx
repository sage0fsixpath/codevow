import { Status } from "./ui";

export type Cell = { ok: number; error: number; other: number };
export interface Env { sdk_version: string; status: string }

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

/** Rows: SDK versions. Columns: which contract allows the responses. Untested is never shown as passed. */
export function Matrix({ environments, matrix }: { environments: Env[]; matrix: Record<string, Record<string, Cell>> }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead className="text-left text-xs text-slate dark:text-slate-d">
          <tr><th className="px-3 py-1.5 font-medium">SDK version</th>{GROUPS.map(([, l]) => <th key={l} className="px-3 font-medium">{l}</th>)}</tr>
        </thead>
        <tbody>
          {environments.map((e) => (
            <tr key={e.sdk_version} className="border-t border-line dark:border-line-d">
              <th scope="row" className="px-3 py-2 text-left font-mono text-sm font-medium">{e.sdk_version}</th>
              {e.status !== "ready" ? (
                <td colSpan={3} className="px-3 py-2"><Status value="environment_failure" /> <span className="ml-2 text-xs">{e.status}: not tested</span></td>
              ) : GROUPS.map(([g]) => <MatrixCell key={g} cell={matrix[e.sdk_version]?.[g]} />)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
