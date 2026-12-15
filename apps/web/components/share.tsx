"use client";

import { useState } from "react";
import { api, ApiError, fmtDate, useApi } from "@/lib/api";
import { useRole } from "./session";
import { Button, ErrorBox, Mono } from "./ui";

interface Share { id: string; token_prefix: string; created_at: string; expires_at: string; views: number; active: boolean }

export function SharePanel({ org, run }: { org: string; run: string }) {
  const { can } = useRole(org);
  const { data, reload } = useApi<{ items: Share[] }>(`/organizations/${org}/runs/${run}/shares`);
  const [url, setUrl] = useState<string | null>(null);
  const [days, setDays] = useState(7);
  const [error, setError] = useState<ApiError | null>(null);

  async function create() {
    try {
      const r = await api<{ url: string }>(`/organizations/${org}/runs/${run}/shares`, { method: "POST", body: { days } });
      setUrl(r.url); setError(null); reload();
    } catch (e) { if (e instanceof ApiError) setError(e); }
  }

  return (
    <div className="space-y-3 text-sm">
      <p>A read-only link to this report for people outside the organization. It shows the matrix, findings and
        reduced responses, never file paths from your runners. Anyone with the link can open it until it expires.</p>
      <ErrorBox error={error} />
      {url ? (
        <div role="status" className="rounded border border-signal/50 bg-signal/5 p-3">
          <p className="font-medium">Link created. Copy it now: it is not shown again.</p>
          <pre className="mt-1 overflow-auto font-mono text-xs">{url}</pre>
          <Button variant="quiet" className="mt-2" onClick={() => navigator.clipboard.writeText(url)}>Copy link</Button>
        </div>
      ) : null}
      {can("write") ? (
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-sm">Expires after{" "}
            <select value={days} onChange={(e) => setDays(Number(e.target.value))}
              className="ml-1 rounded border border-line bg-white px-2 py-1 dark:border-line-d dark:bg-ink-2">
              {[1, 7, 30, 90].map((d) => <option key={d} value={d}>{d} day{d > 1 ? "s" : ""}</option>)}
            </select>
          </label>
          <Button onClick={create}>Create share link</Button>
        </div>
      ) : null}
      {data?.items.length ? (
        <ul className="divide-y divide-line dark:divide-line-d">
          {data.items.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span><Mono>{s.token_prefix}…</Mono> · {s.views} view{s.views === 1 ? "" : "s"} ·{" "}
                {s.active ? `expires ${fmtDate(s.expires_at)}` : "inactive"}</span>
              {s.active && can("write") ? (
                <Button variant="danger" onClick={async () => { await api(`/organizations/${org}/shares/${s.id}`, { method: "DELETE" }); reload(); }}>
                  Revoke
                </Button>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
