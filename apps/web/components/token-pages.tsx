"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError, setCsrf } from "@/lib/api";
import type { Me } from "@/lib/types";
import { Logo } from "./shell";
import { Button, ErrorBox, Field } from "./ui";

function Frame({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <main className="flex min-h-screen items-center justify-center px-4">
      <div className="w-full max-w-sm">
        <Link href="/"><Logo className="text-2xl" /></Link>
        <h1 className="mt-6 font-display text-2xl font-semibold">{title}</h1>
        <div className="mt-4 space-y-4 text-sm">{children}</div>
      </div>
    </main>
  );
}

export function VerifyEmail() {
  const token = useSearchParams().get("token") ?? "";
  const [state, setState] = useState<"working" | "done" | ApiError>("working");
  useEffect(() => {
    api("/auth/verify-email", { method: "POST", body: { token } })
      .then(() => setState("done"))
      .catch((e) => setState(e instanceof ApiError ? e : new ApiError(0, "network", "Cannot reach the server.")));
  }, [token]);
  return (
    <Frame title="Confirm your email">
      {state === "working" ? <p>Confirming…</p> : state === "done" ? (
        <><p>Your email address is confirmed.</p><Link className="text-signal underline dark:text-signal-d" href="/app">Continue to Codevow</Link></>
      ) : <ErrorBox error={state} />}
    </Frame>
  );
}

export function ForgotPassword() {
  const [sent, setSent] = useState<string | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  return (
    <Frame title="Reset your password">
      {sent ? <p role="status">{sent}</p> : (
        <form className="space-y-4" onSubmit={async (e) => {
          e.preventDefault();
          try {
            const r = await api<{ status: string }>("/auth/password-reset/request", { method: "POST", body: Object.fromEntries(new FormData(e.currentTarget)) });
            setSent(r.status);
          } catch (err) { if (err instanceof ApiError) setError(err); }
        }}>
          <p>Enter your account email. If it exists, we send a link that works once, for one hour.</p>
          <ErrorBox error={error} />
          <Field label="Email" name="email" type="email" autoComplete="email" required />
          <Button type="submit" className="w-full justify-center">Send reset link</Button>
        </form>
      )}
      <p><Link className="text-signal underline dark:text-signal-d" href="/signin">Back to sign in</Link></p>
    </Frame>
  );
}

export function ResetPassword() {
  const token = useSearchParams().get("token") ?? "";
  const [done, setDone] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  return (
    <Frame title="Choose a new password">
      {done ? (
        <><p role="status">Password changed. You were signed out everywhere.</p>
          <Link className="text-signal underline dark:text-signal-d" href="/signin">Sign in</Link></>
      ) : (
        <form className="space-y-4" onSubmit={async (e) => {
          e.preventDefault();
          const password = String(new FormData(e.currentTarget).get("password"));
          try { await api("/auth/password-reset", { method: "POST", body: { token, password } }); setDone(true); }
          catch (err) { if (err instanceof ApiError) setError(err); }
        }}>
          <ErrorBox error={error} />
          <Field label="New password" name="password" type="password" autoComplete="new-password" minLength={12} required
            hint="At least 12 characters." />
          <Button type="submit" className="w-full justify-center">Change password</Button>
        </form>
      )}
    </Frame>
  );
}

export function AcceptInvite() {
  const token = useSearchParams().get("token") ?? "";
  const router = useRouter();
  const [invite, setInvite] = useState<{ organization: string; role: string; email: string } | null>(null);
  const [me, setMe] = useState<Me | null | undefined>(undefined);
  const [error, setError] = useState<ApiError | null>(null);
  const next = encodeURIComponent(`/invite?token=${token}`);

  useEffect(() => {
    api<typeof invite>("/invitations/preview", { method: "POST", body: { token } }).then(setInvite)
      .catch((e) => e instanceof ApiError && setError(e));
    api<Me>("/auth/me").then((m) => { setCsrf(m.csrf_token); setMe(m); }).catch(() => setMe(null));
  }, [token]);

  return (
    <Frame title="Join an organization">
      <ErrorBox error={error} />
      {invite ? (
        <>
          <p>You were invited to <strong>{invite.organization}</strong> as <strong>{invite.role}</strong>.
            The invitation is for <strong>{invite.email}</strong>.</p>
          {me === undefined ? null : me ? (
            <Button className="w-full justify-center" onClick={async () => {
              try { const r = await api<{ slug: string }>("/invitations/accept", { method: "POST", body: { token } }); router.replace(`/app/${r.slug}`); }
              catch (e) { if (e instanceof ApiError) setError(e); }
            }}>Join as {me.user.email}</Button>
          ) : (
            <div className="flex gap-3">
              <Link className="text-signal underline dark:text-signal-d" href={`/signup?next=${next}`}>Create an account</Link>
              <Link className="text-signal underline dark:text-signal-d" href={`/signin?next=${next}`}>Sign in</Link>
            </div>
          )}
        </>
      ) : null}
    </Frame>
  );
}
