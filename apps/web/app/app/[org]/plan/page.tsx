"use client";

import { useParams } from "next/navigation";
import { Crumbs } from "@/components/shell";
import { ErrorBox, Panel, Skeleton } from "@/components/ui";
import { useApi } from "@/lib/api";

type Limits = { label: string; price: string; projects: number | null; members: number | null; runners: number | null;
  runs_per_month: number | null; retention_days: number | null; shared_reports: boolean };
interface Usage {
  plan: string; subscription_status: string; billing_mode: "off" | "enforce"; retention_days: number | null;
  entitlements: Limits; plans: Record<string, Limits>;
  usage: { projects: number; members: number; runners: number; runs_per_month: number; executions_this_month: number;
    stored_bytes: number; uploaded_bytes_this_month: number };
}

const METERS: [keyof Usage["usage"] & keyof Limits, string][] = [
  ["runs_per_month", "Runs uploaded this month"], ["projects", "Projects"], ["members", "Members and pending invitations"], ["runners", "Active runners"],
];

const fmtBytes = (n: number) => n < 1024 ? `${n} B` : n < 2 ** 20 ? `${(n / 1024).toFixed(1)} KiB` : `${(n / 2 ** 20).toFixed(1)} MiB`;

export default function Plan() {
  const { org } = useParams<{ org: string }>();
  const { data, error, loading } = useApi<Usage>(`/organizations/${org}/usage`);
  const enforce = data?.billing_mode === "enforce";

  return (
    <>
      <Crumbs items={[{ href: `/app/${org}`, label: "Overview" }, { label: "Plan and usage" }]} />
      <h1 className="mb-4 font-display text-2xl font-semibold">Plan and usage</h1>
      <ErrorBox error={error} />
      {loading && !data ? <Skeleton rows={5} /> : data ? (
        <div className="space-y-6">
          <div role="note" className="rounded-md border border-line bg-white p-4 text-sm dark:border-line-d dark:bg-ink-2">
            {enforce ? (
              <>This organization is on the <strong>{data.entitlements.label}</strong> plan ({data.subscription_status}).
                Paid plans cannot be bought yet: payment processing is not active, and prices are proposals.</>
            ) : (
              <>This server runs without plan limits (self-hosted mode). Usage is shown for your information.</>
            )}
          </div>

          <Panel title="Usage">
            <ul className="space-y-4">
              {METERS.map(([k, text]) => {
                const used = data.usage[k];
                const limit = enforce ? (data.entitlements[k] as number | null) : null;
                const pct = limit ? Math.min(100, (used / limit) * 100) : 0;
                return (
                  <li key={k}>
                    <div className="flex justify-between text-sm"><span>{text}</span>
                      <span className="font-mono tabular">{used}{limit ? ` of ${limit}` : ""}</span></div>
                    {limit ? (
                      <div role="meter" aria-valuemin={0} aria-valuemax={limit} aria-valuenow={used} aria-label={text}
                        className="mt-1 h-1.5 rounded bg-ink/10 dark:bg-white/10">
                        <div className={`h-full rounded ${pct >= 100 ? "bg-fail" : pct >= 80 ? "bg-warn" : "bg-signal"}`} style={{ width: `${pct}%` }} />
                      </div>
                    ) : null}
                  </li>
                );
              })}
            </ul>
            <p className="mt-4 text-sm text-slate dark:text-slate-d">
              {data.usage.executions_this_month.toLocaleString()} SDK executions this month (they ran on your runners) ·
              {" "}{fmtBytes(data.usage.uploaded_bytes_this_month)} uploaded this month · {fmtBytes(data.usage.stored_bytes)} stored ·
              {" "}results kept {data.retention_days ? `${data.retention_days} days` : "until deleted"}.
            </p>
          </Panel>

          <Panel title="Plans (proposed)">
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-slate dark:text-slate-d">
                  <tr><th className="py-1.5 font-medium">Plan</th><th className="font-medium">Price</th><th className="font-medium">Projects</th>
                    <th className="font-medium">Members</th><th className="font-medium">Runs / month</th><th className="font-medium">History</th><th className="font-medium">Shared reports</th></tr>
                </thead>
                <tbody>
                  {Object.entries(data.plans).map(([key, p]) => (
                    <tr key={key} className="border-t border-line dark:border-line-d">
                      <td className="py-2 font-medium">{p.label}{key === data.plan && enforce ? <span className="ml-2 text-xs text-signal dark:text-signal-d">current</span> : null}</td>
                      <td>{p.price}</td><td className="tabular">{p.projects ?? "Unlimited"}</td><td className="tabular">{p.members ?? "Unlimited"}</td>
                      <td className="tabular">{p.runs_per_month?.toLocaleString() ?? "Unlimited"}</td>
                      <td>{p.retention_days ? `${p.retention_days} days` : "Custom"}</td><td>{p.shared_reports ? "Yes" : "No"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="mt-2 text-xs text-slate dark:text-slate-d">The CLI and local reports stay free on every plan. Prices are hypotheses until validated with customers.</p>
          </Panel>
        </div>
      ) : null}
    </>
  );
}
