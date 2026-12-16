"use client";

import { useState } from "react";
import { api, ApiError, fmtDate, useApi } from "@/lib/api";
import { useRole, useSession } from "./session";
import { Button, ErrorBox, Field, Mono, Panel, Skeleton } from "./ui";

export const SSO_ERRORS: Record<string, string> = {
  state: "The sign-in could not be matched to this browser. Start again from this page.",
  expired: "That sign-in link was already used or took too long. Start again.",
  provider: "Your identity provider did not complete the sign-in.",
  token: "Your identity provider's answer could not be verified. Ask your administrator to check the SSO settings.",
  email: "Your identity provider did not confirm your email address.",
  not_invited: "You have not been invited to this organization. Ask an admin to invite your work email.",
  account_exists: "A Codevow account already uses this email. Sign in with your password, then link single sign-on from your account page.",
  not_member: "You are not a member of this organization.",
  link_conflict: "This identity provider account is already linked to another Codevow user.",
};

async function go(path: string, org: string, setError: (e: ApiError) => void) {
  try {
    const r = await api<{ redirect_url: string }>(path, { method: "POST", body: { org } });
    window.location.assign(r.redirect_url);
  } catch (e) { if (e instanceof ApiError) setError(e); }
}

export function SsoSignIn({ initialOrg = "" }: { initialOrg?: string }) {
  const [error, setError] = useState<ApiError | null>(null);
  return (
    <form className="space-y-3" onSubmit={(e) => {
      e.preventDefault();
      go("/auth/sso/start", String(new FormData(e.currentTarget).get("org")), setError);
    }}>
      <ErrorBox error={error} />
      <Field label="Organization" name="org" required defaultValue={initialOrg} placeholder="acme"
        hint="The organization's Codevow URL name. You will continue at your company's sign-in page." />
      <Button type="submit" variant="quiet" className="w-full justify-center">Continue with single sign-on</Button>
    </form>
  );
}

interface Conn { issuer: string; client_id: string; sso_required: boolean; updated_at: string; redirect_uri: string }

export function SsoSettings({ org }: { org: string }) {
  const { can } = useRole(org);
  const { data, loading, reload } = useApi<{ connection: Conn | null; redirect_uri: string }>(`/organizations/${org}/sso`);
  const [error, setError] = useState<ApiError | null>(null);
  const [saved, setSaved] = useState("");
  const c = data?.connection;
  const owner = can("owner");

  async function save(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const body = { issuer: String(f.get("issuer")), client_id: String(f.get("client_id")),
      client_secret: String(f.get("client_secret") || "") || null, sso_required: f.get("sso_required") === "on" };
    try { await api(`/organizations/${org}/sso`, { method: "PUT", body }); setError(null); setSaved("Saved and verified with your identity provider."); reload(); }
    catch (err) { if (err instanceof ApiError) { setError(err); setSaved(""); } }
  }

  return (
    <Panel title="Single sign-on (OpenID Connect)">
      {loading && !data ? <Skeleton /> : (
        <div className="space-y-4 text-sm">
          <p>Members sign in through your identity provider (Okta, Microsoft Entra ID, Google Workspace, Auth0, Keycloak
            and others). New members still need an invitation; existing members link their account from their account page.</p>
          <p>Register this redirect URI with your provider: <Mono>{data?.redirect_uri}</Mono></p>
          <ErrorBox error={error} />
          {saved ? <p role="status">{saved}</p> : null}
          {owner ? (
            <form onSubmit={save} className="grid gap-4 sm:grid-cols-2">
              <Field label="Issuer URL" name="issuer" required defaultValue={c?.issuer} placeholder="https://acme.okta.com"
                hint="Codevow reads its .well-known/openid-configuration." />
              <Field label="Client ID" name="client_id" required defaultValue={c?.client_id} />
              <Field label="Client secret" name="client_secret" type="password" autoComplete="off" required={!c}
                hint={c ? "Leave empty to keep the stored secret. It is stored encrypted." : "Stored encrypted."} />
              <label className="flex items-center gap-2 self-end pb-2">
                <input type="checkbox" name="sso_required" defaultChecked={c?.sso_required} className="size-4 accent-signal" />
                Require single sign-on for members (owners can still use a password)
              </label>
              <div className="flex gap-3 sm:col-span-2">
                <Button type="submit">{c ? "Save changes" : "Connect identity provider"}</Button>
                {c ? <Button type="button" variant="danger" onClick={async () => {
                  if (!confirm("Remove single sign-on? Members will sign in with passwords again; SSO-only members will need a password reset.")) return;
                  await api(`/organizations/${org}/sso`, { method: "DELETE" }); reload();
                }}>Remove</Button> : null}
              </div>
            </form>
          ) : c ? (
            <p>Connected to <Mono>{c.issuer}</Mono>{c.sso_required ? "; required for members" : ""}. Only owners can change it.</p>
          ) : <p>Not configured. Only owners can connect an identity provider.</p>}
        </div>
      )}
    </Panel>
  );
}

export function LinkedSignIns() {
  const { me } = useSession();
  const { data, reload } = useApi<{ items: { id: string; org: string; org_name: string; email: string; linked_at: string }[]; has_password: boolean }>("/auth/sso/identities");
  const [error, setError] = useState<ApiError | null>(null);
  const linked = new Set(data?.items.map((i) => i.org));
  return (
    <Panel title="Single sign-on">
      <div className="space-y-3 text-sm">
        <ErrorBox error={error} />
        {data?.items.length ? (
          <ul className="divide-y divide-line dark:divide-line-d">
            {data.items.map((i) => (
              <li key={i.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
                <span>{i.org_name} <span className="text-xs text-slate dark:text-slate-d">as {i.email || "unknown email"} · linked {fmtDate(i.linked_at)}</span></span>
                <Button variant="quiet" onClick={async () => {
                  if (!data.has_password && !confirm("You have no password. After unlinking, use \"Forgot your password?\" to set one. Continue?")) return;
                  await api(`/auth/sso/identities/${i.id}`, { method: "DELETE" }); reload();
                }}>Unlink</Button>
              </li>
            ))}
          </ul>
        ) : <p>No linked identity providers.</p>}
        {me.organizations.filter((o) => !linked.has(o.slug)).map((o) => (
          <Button key={o.slug} variant="quiet" onClick={() => go("/auth/sso/link", o.slug, setError)}>Link single sign-on for {o.name}</Button>
        ))}
      </div>
    </Panel>
  );
}
