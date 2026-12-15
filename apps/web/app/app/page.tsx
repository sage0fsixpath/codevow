"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Logo, SignOut } from "@/components/shell";
import { useSession } from "@/components/session";
import { Button, ErrorBox, Field, Panel, ThemeToggle } from "@/components/ui";
import { api, ApiError } from "@/lib/api";

export default function Organizations() {
  const { me, reload } = useSession();
  const router = useRouter();
  const [error, setError] = useState<ApiError | null>(null);

  async function create(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = Object.fromEntries(new FormData(e.currentTarget)) as Record<string, string>;
    try {
      const org = await api<{ slug: string }>("/organizations", { method: "POST", body: f });
      await reload();
      router.push(`/app/${org.slug}`);
    } catch (err) {
      if (err instanceof ApiError) setError(err);
    }
  }

  return (
    <div className="mx-auto max-w-2xl px-4 py-8">
      <header className="mb-8 flex items-center justify-between">
        <Logo />
        <div className="flex items-center gap-1"><ThemeToggle /><SignOut /></div>
      </header>
      <h1 className="font-display text-2xl font-semibold">Organizations</h1>
      <p className="mt-1 text-sm text-slate dark:text-slate-d">Signed in as {me.user.email}.</p>

      {me.organizations.length ? (
        <ul className="mt-6 divide-y divide-line rounded-md border border-line bg-white dark:divide-line-d dark:border-line-d dark:bg-ink-2">
          {me.organizations.map((o) => (
            <li key={o.slug}>
              <Link href={`/app/${o.slug}`} className="flex items-center justify-between px-4 py-3 hover:bg-ink/[0.03] dark:hover:bg-white/[0.03]">
                <span className="font-medium">{o.name}</span>
                <span className="font-mono text-xs text-slate dark:text-slate-d">{o.slug} · {o.role}</span>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-6 text-sm">You are not in an organization yet. Create one, or ask an owner to add {me.user.email}.</p>
      )}

      <Panel title="New organization" className="mt-8">
        <form onSubmit={create} className="grid gap-4 sm:grid-cols-2">
          <div className="sm:col-span-2"><ErrorBox error={error} /></div>
          <Field label="Name" name="name" required placeholder="Acme Payments" />
          <Field label="URL slug" name="slug" required pattern="[a-z0-9][a-z0-9\-]{1,62}[a-z0-9]" placeholder="acme"
            hint="Lowercase letters, numbers and dashes." />
          <div><Button type="submit">Create organization</Button></div>
        </form>
      </Panel>
    </div>
  );
}
