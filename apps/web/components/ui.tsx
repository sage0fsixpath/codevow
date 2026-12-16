"use client";

import {
  AlertTriangle, CheckCircle2, CircleDashed, CircleHelp, Moon, OctagonX, Sun,
} from "lucide-react";
import { useEffect, useState } from "react";
import type { ApiError } from "@/lib/api";

type Tone = "pass" | "warn" | "fail" | "neutral";

const TONE: Record<Tone, string> = {
  pass: "text-pass-text dark:text-pass-d border-pass/40 dark:border-pass-d/40 bg-pass/5",
  warn: "text-warn-text dark:text-warn-d border-warn/40 dark:border-warn-d/40 bg-warn/5",
  fail: "text-fail-text dark:text-fail-d border-fail/40 dark:border-fail-d/40 bg-fail/5",
  neutral: "text-slate dark:text-slate-d border-line dark:border-line-d bg-transparent",
};
const ICON = { pass: CheckCircle2, warn: AlertTriangle, fail: OctagonX, neutral: CircleHelp };

const LABELS: Record<string, [string, Tone]> = {
  block: ["Blocked", "fail"],
  review_required: ["Review required", "warn"],
  insufficient_evidence: ["Insufficient evidence", "neutral"],
  safe_under_tested_conditions: ["Safe under tested conditions", "pass"],
  confirmed_regression: ["Confirmed regression", "fail"],
  existing_baseline_failure: ["Existing baseline failure", "warn"],
  potential_behavioral_difference: ["Potential behavioral difference", "warn"],
  flaky: ["Flaky", "neutral"],
  inconclusive: ["Inconclusive", "neutral"],
  environment_failure: ["Environment failure", "neutral"],
  intentional_change: ["Intentional change", "pass"],
  ok: ["Pass", "pass"], error: ["Fail", "fail"], timeout: ["Inconclusive", "neutral"], crash: ["Inconclusive", "neutral"],
};

export const label = (key: string) => LABELS[key]?.[0] ?? key.replaceAll("_", " ");
export const tone = (key: string): Tone => LABELS[key]?.[1] ?? "neutral";

/** Status is always icon + text; color is never the only signal. */
export function Status({ value, compact = false }: { value: string; compact?: boolean }) {
  const t = tone(value);
  const Icon = ICON[t];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded border px-1.5 py-0.5 text-xs font-medium whitespace-nowrap ${TONE[t]}`}>
      <Icon aria-hidden size={13} strokeWidth={2.25} />
      {compact ? null : label(value)}
      {compact ? <span className="sr-only">{label(value)}</span> : null}
    </span>
  );
}

export function Button({ variant = "primary", className = "", ...p }:
  React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "quiet" | "danger" }) {
  const v = {
    primary: "bg-signal text-white hover:bg-[#3262c4] disabled:opacity-50",
    quiet: "border border-line dark:border-line-d hover:bg-ink/5 dark:hover:bg-white/5",
    danger: "border border-fail/50 text-fail-text dark:text-fail-d hover:bg-fail/10",
  }[variant];
  return <button className={`inline-flex items-center gap-2 rounded px-3 py-1.5 text-sm font-medium ${v} ${className}`} {...p} />;
}

export function Field({ label: text, hint, error, ...p }:
  React.InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string; error?: string }) {
  const id = p.id ?? p.name;
  return (
    <label htmlFor={id} className="block text-sm">
      <span className="font-medium">{text}</span>
      <input id={id} aria-invalid={!!error} aria-describedby={error ? `${id}-err` : undefined}
        className="mt-1 block w-full rounded border border-line bg-white px-2.5 py-1.5 dark:border-line-d dark:bg-ink-2"
        {...p} />
      {hint && !error ? <span className="mt-1 block text-xs text-slate dark:text-slate-d">{hint}</span> : null}
      {error ? <span id={`${id}-err`} className="mt-1 block text-xs text-fail-text dark:text-fail-d">{error}</span> : null}
    </label>
  );
}

export function Panel({ title, action, children, className = "" }:
  { title?: string; action?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return (
    <section className={`rounded-md border border-line bg-white dark:border-line-d dark:bg-ink-2 ${className}`}>
      {title ? (
        <header className="flex items-center justify-between border-b border-line px-4 py-2.5 dark:border-line-d">
          <h2 className="font-display text-sm font-semibold uppercase tracking-wide text-slate dark:text-slate-d">{title}</h2>
          {action}
        </header>
      ) : null}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function Empty({ title, children }: { title: string; children?: React.ReactNode }) {
  return (
    <div className="rounded-md border border-dashed border-line px-6 py-10 text-center dark:border-line-d">
      <CircleDashed aria-hidden className="mx-auto mb-2 text-slate dark:text-slate-d" size={20} />
      <p className="font-medium">{title}</p>
      {children ? <div className="mt-2 text-sm text-slate dark:text-slate-d">{children}</div> : null}
    </div>
  );
}

export function ErrorBox({ error }: { error: ApiError | Error | null }) {
  if (!error) return null;
  const sso = "code" in error && error.code === "sso_required";
  const org = sso && typeof window !== "undefined" ? window.location.pathname.split("/")[2] : "";
  return (
    <div role="alert" className="rounded border border-fail/40 bg-fail/5 px-3 py-2 text-sm text-fail-text dark:text-fail-d">
      {error.message}
      {sso ? <> <a className="underline" href={`/signin?sso_org=${encodeURIComponent(org)}`}>Sign in with SSO</a></> : null}
    </div>
  );
}

export function Skeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div aria-busy="true" aria-label="Loading" className="space-y-2">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="h-8 animate-pulse rounded bg-ink/5 dark:bg-white/5" />
      ))}
    </div>
  );
}

export function Mono({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <code className={`font-mono text-[0.8125rem] ${className}`}>{children}</code>;
}

export function JsonBlock({ value, highlight = [] }: { value: unknown; highlight?: string[] }) {
  // Rendered as text nodes only: values from SDKs and contracts are untrusted.
  const lines = JSON.stringify(value, null, 2).split("\n");
  return (
    <pre className="overflow-auto rounded bg-ink/[0.04] p-3 font-mono text-[0.8125rem] leading-relaxed dark:bg-white/[0.04]">
      {lines.map((l, i) => {
        const key = l.match(/^\s*"([^"]+)":/)?.[1];
        const hit = key !== undefined && highlight.includes(key);
        return <span key={i} className={`block ${hit ? "-mx-3 border-l-2 border-signal bg-signal/10 px-[10px]" : ""}`}>{l}</span>;
      })}
    </pre>
  );
}

export function ThemeToggle() {
  const [dark, setDark] = useState(false);
  useEffect(() => setDark(document.documentElement.classList.contains("dark")), []);
  const flip = () => {
    const next = !dark;
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("codevow-theme", next ? "dark" : "light");
    setDark(next);
  };
  return (
    <button onClick={flip} aria-label={dark ? "Use light theme" : "Use dark theme"} title={dark ? "Light theme" : "Dark theme"}
      className="rounded p-1.5 text-slate hover:bg-ink/5 dark:text-slate-d dark:hover:bg-white/5">
      {dark ? <Sun size={16} aria-hidden /> : <Moon size={16} aria-hidden />}
    </button>
  );
}
