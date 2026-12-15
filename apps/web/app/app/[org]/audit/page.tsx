"use client";

import { useParams } from "next/navigation";
import { useState } from "react";
import { Crumbs } from "@/components/shell";
import { Button, Empty, ErrorBox, Mono, Skeleton } from "@/components/ui";
import { fmtDate, useApi } from "@/lib/api";
import type { Paged } from "@/lib/types";

interface Event { id: string; action: string; target: string; actor: string | null; details: Record<string, unknown>; ip: string; created_at: string }
const PAGE = 50;

export default function Audit() {
  const { org } = useParams<{ org: string }>();
  const [offset, setOffset] = useState(0);
  const { data, error, loading } = useApi<Paged<Event>>(`/organizations/${org}/audit-logs?limit=${PAGE}&offset=${offset}`);

  return (
    <>
      <Crumbs items={[{ href: `/app/${org}`, label: "Overview" }, { label: "Audit log" }]} />
      <h1 className="mb-1 font-display text-2xl font-semibold">Audit log</h1>
      <p className="mb-4 text-sm text-slate dark:text-slate-d">Membership, runner, project and upload events. Visible to owners and admins.</p>
      <ErrorBox error={error} />
      {loading && !data ? <Skeleton rows={6} /> : data && !data.items.length ? <Empty title="No events yet" /> : data ? (
        <>
          <div className="overflow-x-auto rounded-md border border-line bg-white dark:border-line-d dark:bg-ink-2">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-slate dark:text-slate-d">
                <tr><th className="px-4 py-2 font-medium">When</th><th className="font-medium">Action</th><th className="font-medium">Actor</th><th className="font-medium">Target</th><th className="pr-4 font-medium">Details</th></tr>
              </thead>
              <tbody>
                {data.items.map((e) => (
                  <tr key={e.id} className="border-t border-line align-top dark:border-line-d">
                    <td className="whitespace-nowrap px-4 py-2">{fmtDate(e.created_at)}</td>
                    <td><Mono>{e.action}</Mono></td>
                    <td>{e.actor ?? "—"}</td>
                    <td className="break-all">{e.target}</td>
                    <td className="pr-4"><Mono className="text-xs break-all">{Object.keys(e.details).length ? JSON.stringify(e.details) : ""}</Mono></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex items-center gap-3 text-sm">
            <span className="text-slate dark:text-slate-d">{offset + 1}–{offset + data.items.length} of {data.total}</span>
            <Button variant="quiet" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>Previous</Button>
            <Button variant="quiet" disabled={offset + PAGE >= data.total} onClick={() => setOffset(offset + PAGE)}>Next</Button>
          </div>
        </>
      ) : null}
    </>
  );
}
