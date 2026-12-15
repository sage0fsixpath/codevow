"use client";

import { useParams } from "next/navigation";
import { SiteFooter } from "@/components/marketing";
import { type Cell, Matrix } from "@/components/matrix";
import { Logo } from "@/components/shell";
import { ErrorBox, JsonBlock, Mono, Skeleton, Status } from "@/components/ui";
import { fmtDate, useApi } from "@/lib/api";
import type { Finding } from "@/lib/types";

interface Shared {
  organization: string; project: string; release: string | null; decision: string; uploaded_at: string; expires_at: string;
  results: {
    operation: string; package: string; seed: number; matrix: Record<string, Record<string, Cell>>;
    environments: { sdk_version: string; status: string; runtime: string }[]; findings: Finding[]; limitations: string[];
    summary: { cases: number; executions: number };
  };
}

export default function SharedReport() {
  const { token } = useParams<{ token: string }>();
  const { data, error, loading } = useApi<Shared>(`/shared/${encodeURIComponent(token)}`);
  const r = data?.results;

  return (
    <>
      <header className="border-b border-line dark:border-line-d">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-5 py-3">
          <Logo />
          <span className="font-mono text-xs text-slate dark:text-slate-d">Shared compatibility report · read only</span>
        </div>
      </header>
      <main className="mx-auto max-w-5xl space-y-8 px-5 py-10">
        <ErrorBox error={error} />
        {loading && !data ? <Skeleton rows={6} /> : data && r ? (
          <>
            <div>
              <p className="text-sm text-slate dark:text-slate-d">{data.organization} · {data.project}{data.release ? ` · ${data.release}` : ""}</p>
              <h1 className="mt-1 font-display text-3xl font-semibold"><Mono className="text-2xl">{r.operation}</Mono></h1>
              <p className="mt-2 flex flex-wrap items-center gap-3 text-sm">
                <Status value={data.decision} />
                <span>{r.summary.cases} schema-valid cases · {r.summary.executions} executions · {r.package} · seed {r.seed}</span>
              </p>
              <p className="mt-1 text-xs text-slate dark:text-slate-d">Uploaded {fmtDate(data.uploaded_at)} · this link expires {fmtDate(data.expires_at)}</p>
            </div>

            <section>
              <h2 className="mb-2 font-display text-lg font-semibold">Compatibility matrix</h2>
              <Matrix environments={r.environments} matrix={r.matrix} />
            </section>

            <section>
              <h2 className="mb-2 font-display text-lg font-semibold">Findings ({r.findings.length})</h2>
              {r.findings.length ? (
                <ol className="space-y-4">
                  {r.findings.map((f) => (
                    <li key={f.id} className="rounded-md border border-line p-4 dark:border-line-d">
                      <div className="flex flex-wrap items-center gap-2">
                        <Mono>{f.id}</Mono><Status value={f.classification} /><Mono className="text-xs">{r.package}=={f.sdk_version}</Mono>
                      </div>
                      <p className="mt-2 text-sm leading-relaxed">{f.explanation}</p>
                      {f.reduced !== null && f.reduced !== undefined ? (
                        <div className="mt-2"><p className="mb-1 text-xs text-slate dark:text-slate-d">Smallest failing response found</p><JsonBlock value={f.reduced} /></div>
                      ) : null}
                    </li>
                  ))}
                </ol>
              ) : <p className="text-sm">No findings under the tested conditions.</p>}
            </section>

            <section>
              <h2 className="mb-2 font-display text-lg font-semibold">Limitations</h2>
              <ul className="list-disc space-y-1 pl-5 text-sm">{r.limitations.map((l) => <li key={l}>{l}</li>)}</ul>
            </section>
          </>
        ) : null}
      </main>
      <SiteFooter />
    </>
  );
}
