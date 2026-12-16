"use client";

import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Crumbs } from "@/components/shell";
import { useSession } from "@/components/session";
import { Button, Empty, ErrorBox, Field, Mono, Panel, Skeleton } from "@/components/ui";
import { api, ApiError, fmtDate, useApi } from "@/lib/api";

interface Runner { id: string; name: string; project: string | null; token_prefix: string; status: string; created_at: string; last_seen_at: string | null; revoked_at: string | null }

export default function Runners() {
  const { org } = useParams<{ org: string }>();
  const { me } = useSession();
  const role = me.organizations.find((o) => o.slug === org)?.role;
  const canManage = role === "owner" || role === "admin";
  const { data, error, loading, reload } = useApi<{ items: Runner[] }>(`/organizations/${org}/runners`);
  const projects = useApi<{ items: { slug: string; name: string }[] }>(`/organizations/${org}/projects`);
  const [created, setCreated] = useState<(Runner & { token: string }) | null>(null);
  const [formError, setFormError] = useState<ApiError | null>(null);
  const [origin, setOrigin] = useState("https://your-codevow-server");
  useEffect(() => setOrigin(window.location.origin), []);

  async function create(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    try {
      setCreated(await api(`/organizations/${org}/runners`, { method: "POST", body: { name: f.name, project: f.project || null } }));
      setFormError(null); reload();
    } catch (err) { if (err instanceof ApiError) setFormError(err); }
  }

  return (
    <>
      <Crumbs items={[{ href: `/app/${org}`, label: "Overview" }, { label: "Runners" }]} />
      <h1 className="mb-1 font-display text-2xl font-semibold">Runners</h1>
      <p className="mb-4 max-w-2xl text-sm text-slate dark:text-slate-d">
        A runner is a machine you control (a laptop or a CI job) that executes your SDKs and uploads results.
        Codevow never runs your SDK code on its servers; the runner only makes outbound uploads.
      </p>

      {created ? (
        <div role="status" className="mb-6 rounded-md border border-signal/50 bg-signal/5 p-4 text-sm">
          <p className="font-medium">Runner “{created.name}” created. Copy its token now: it will not be shown again.</p>
          <pre className="mt-2 overflow-auto rounded bg-white p-2 font-mono text-xs dark:bg-ink-2">{created.token}</pre>
          <Button variant="quiet" className="mt-2" onClick={() => navigator.clipboard.writeText(created.token)}>Copy token</Button>
        </div>
      ) : null}

      <ErrorBox error={error} />
      {loading && !data ? <Skeleton /> : data?.items.length ? (
        <div className="overflow-x-auto rounded-md border border-line bg-white dark:border-line-d dark:bg-ink-2">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-slate dark:text-slate-d">
              <tr><th className="px-4 py-2 font-medium">Name</th><th className="font-medium">Project</th><th className="font-medium">Token</th>
                <th className="font-medium">Status</th><th className="font-medium">Last upload</th><th className="pr-4" /></tr>
            </thead>
            <tbody>
              {data.items.map((r) => (
                <tr key={r.id} className="border-t border-line dark:border-line-d">
                  <td className="px-4 py-2 font-medium">{r.name}</td>
                  <td>{r.project ?? "Any project"}</td>
                  <td><Mono>{r.token_prefix}…</Mono></td>
                  <td>{r.status}</td>
                  <td>{fmtDate(r.last_seen_at)}</td>
                  <td className="pr-4 text-right">
                    {canManage && !r.revoked_at ? (
                      <Button variant="danger" onClick={async () => {
                        if (confirm(`Revoke runner “${r.name}”? Uploads with its token will be rejected immediately.`)) {
                          await api(`/organizations/${org}/runners/${r.id}`, { method: "DELETE" }); reload();
                        }
                      }}>Revoke</Button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : <Empty title="No runners yet">{canManage ? "Create one below." : "Ask an admin to create a runner."}</Empty>}

      {canManage ? (
        <Panel title="New runner" className="mt-6">
          <form onSubmit={create} className="grid gap-4 sm:grid-cols-3">
            <div className="sm:col-span-3"><ErrorBox error={formError} /></div>
            <Field label="Name" name="name" required placeholder="github-actions" />
            <label className="block text-sm"><span className="font-medium">Restrict to project</span>
              <select name="project" className="mt-1 block w-full rounded border border-line bg-white px-2.5 py-1.5 dark:border-line-d dark:bg-ink-2">
                <option value="">Any project in this organization</option>
                {projects.data?.items.map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}
              </select>
            </label>
            <div className="self-end"><Button type="submit">Create runner</Button></div>
          </form>
        </Panel>
      ) : null}

      <Panel title="Run a test and upload it" className="mt-6">
        <div id="run" className="scroll-mt-20 space-y-3 text-sm">
          <p>On the runner, with Python 3.11+:</p>
          <pre className="overflow-auto rounded bg-ink p-3 font-mono text-xs leading-relaxed text-[#e8ebef]">{`pip install "git+https://github.com/sage0fsixpath/codevow@v0.1.1#subdirectory=packages/engine"
codevow init            # writes codevow.yaml and an adapter template
codevow validate codevow.yaml
codevow run codevow.yaml --out codevow-results

# token from this page, kept out of shell history and logs
export CODEVOW_TOKEN=cvr_...
codevow upload codevow-results --server ${origin} --project <project-slug> --release <version>`}</pre>
          <p className="text-slate dark:text-slate-d">
            Only the evidence for findings is uploaded by default; the full case set stays on the runner unless you pass
            <Mono> --include-all-cases</Mono>. In GitHub Actions, use the Codevow action and add the upload step with the token stored as a repository secret.
          </p>
        </div>
      </Panel>
    </>
  );
}
