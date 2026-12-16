"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { api, ApiError, setCsrf } from "@/lib/api";
import type { Me } from "@/lib/types";
import { Logo } from "./shell";
import { SSO_ERRORS, SsoSignIn } from "./sso";
import { Button, ErrorBox, Field } from "./ui";

export function AuthForm({ mode }: { mode: "signin" | "signup" }) {
  const router = useRouter();
  const params = useSearchParams();
  const [error, setError] = useState<ApiError | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);

  // Only same-site paths: never redirect to an attacker-supplied URL.
  const next = params.get("next");
  const target = next && /^\/(app|invite)(\/|\?|$)/.test(next) ? next : "/app";
  const ssoError = params.get("sso_error");

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    setBusy(true); setError(null); setFieldErrors({});
    try {
      const me = await api<Me>(mode === "signin" ? "/auth/login" : "/auth/register", { method: "POST", body: form });
      setCsrf(me.csrf_token);
      router.replace(target);
    } catch (err) {
      if (err instanceof ApiError) {
        setError(err);
        setFieldErrors(Object.fromEntries((err.fields ?? []).map((f) => [f.field, f.message])));
      }
    } finally {
      setBusy(false);
    }
  }

  const signup = mode === "signup";
  return (
    <main className="flex min-h-screen items-center justify-center px-4">
      <div className="w-full max-w-sm">
        <Link href="/"><Logo className="text-2xl" /></Link>
        <h1 className="mt-6 font-display text-2xl font-semibold">{signup ? "Create your account" : "Sign in"}</h1>
        <p className="mt-1 text-sm text-slate dark:text-slate-d">
          {signup ? "The CLI works without an account. An account adds shared history, releases and runners."
            : "Use the email and password you signed up with."}
        </p>
        <form onSubmit={submit} className="mt-6 space-y-4" noValidate>
          <ErrorBox error={error} />
          {signup ? <Field label="Name" name="name" autoComplete="name" required error={fieldErrors.name} /> : null}
          <Field label="Email" name="email" type="email" autoComplete="email" required error={fieldErrors.email} />
          <Field label="Password" name="password" type="password" required minLength={signup ? 12 : undefined}
            autoComplete={signup ? "new-password" : "current-password"}
            hint={signup ? "At least 12 characters. A passphrase works well." : undefined} error={fieldErrors.password} />
          <Button type="submit" disabled={busy} className="w-full justify-center">
            {busy ? "Working…" : signup ? "Create account" : "Sign in"}
          </Button>
        </form>
        <p className="mt-6 text-sm text-slate dark:text-slate-d">
          {signup ? <>Already have an account? <Link className="text-signal underline dark:text-signal-d" href={`/signin${next ? `?next=${encodeURIComponent(next)}` : ""}`}>Sign in</Link></>
            : <>New to Codevow? <Link className="text-signal underline dark:text-signal-d" href={`/signup${next ? `?next=${encodeURIComponent(next)}` : ""}`}>Create an account</Link></>}
        </p>
        {!signup ? (
          <>
            <p className="mt-2 text-sm"><Link className="text-signal underline dark:text-signal-d" href="/forgot-password">Forgot your password?</Link></p>
            <div className="mt-8 border-t border-line pt-6 dark:border-line-d">
              {ssoError ? <p role="alert" className="mb-3 text-sm text-fail-text dark:text-fail-d">{SSO_ERRORS[ssoError] ?? "Single sign-on failed. Try again."}</p> : null}
              <SsoSignIn initialOrg={params.get("sso_org") ?? ""} />
            </div>
          </>
        ) : null}
      </div>
    </main>
  );
}
