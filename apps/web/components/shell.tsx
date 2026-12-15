"use client";

import {
  Activity, BookOpen, FolderGit2, Gauge, KeyRound, ListChecks, LogOut, Rocket, ScrollText, Server, Users,
} from "lucide-react";
import Link from "next/link";
import { useParams, usePathname, useRouter } from "next/navigation";
import { api, setCsrf } from "@/lib/api";
import { useSession } from "./session";
import { ThemeToggle } from "./ui";

const NAV = [
  { group: "Workspace", items: [
    { href: "", label: "Overview", icon: Gauge },
    { href: "/runs", label: "Test runs", icon: Activity },
    { href: "/releases", label: "Releases", icon: Rocket },
    { href: "/projects", label: "Projects", icon: FolderGit2 },
  ] },
  { group: "Setup", items: [
    { href: "/runners", label: "Runners", icon: Server },
    { href: "/members", label: "Members", icon: Users },
    { href: "/audit", label: "Audit log", icon: ScrollText },
  ] },
];
// Shown, never linked: the product does not have these yet.
const PLANNED = ["Policy editor", "Regression test library", "Integrations", "Shared reports", "Intelligence", "Billing"];

export function Logo({ className = "" }: { className?: string }) {
  return (
    <span className={`font-display text-lg font-semibold tracking-tight ${className}`}>
      codevow<span className="text-signal dark:text-signal-d">.</span>
    </span>
  );
}

export function SignOut() {
  const router = useRouter();
  return (
    <button className="inline-flex items-center gap-1.5 rounded px-2 py-1 text-sm text-slate hover:bg-ink/5 dark:text-slate-d dark:hover:bg-white/5"
      onClick={async () => { await api("/auth/logout", { method: "POST" }).catch(() => null); setCsrf(null); router.replace("/signin"); }}>
      <LogOut size={14} aria-hidden /> Sign out
    </button>
  );
}

export function Crumbs({ items }: { items: { href?: string; label: string }[] }) {
  return (
    <nav aria-label="Breadcrumb" className="mb-4 text-sm text-slate dark:text-slate-d">
      <ol className="flex flex-wrap items-center gap-1.5">
        {items.map((c, i) => (
          <li key={i} className="flex items-center gap-1.5">
            {i > 0 ? <span aria-hidden>/</span> : null}
            {c.href ? <Link className="hover:underline" href={c.href}>{c.label}</Link>
              : <span aria-current="page" className="text-ink dark:text-white">{c.label}</span>}
          </li>
        ))}
      </ol>
    </nav>
  );
}

export function OrgShell({ children }: { children: React.ReactNode }) {
  const { me } = useSession();
  const { org } = useParams<{ org: string }>();
  const path = usePathname();
  const router = useRouter();
  const base = `/app/${org}`;
  const current = me.organizations.find((o) => o.slug === org);

  return (
    <div className="flex min-h-screen">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:z-50 focus:bg-white focus:p-2">Skip to content</a>
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col bg-ink text-[#d6dbe1] md:flex">
        <div className="px-5 py-4"><Link href={base}><Logo className="text-white" /></Link></div>
        <nav aria-label="Main" className="flex-1 overflow-y-auto px-3 text-sm">
          {NAV.map((g) => (
            <div key={g.group} className="mb-4">
              <p className="px-2 pb-1 font-mono text-[0.6875rem] uppercase tracking-wider text-[#8b95a2]">{g.group}</p>
              {g.items.map(({ href, label, icon: Icon }) => {
                const to = base + href;
                const active = href === "" ? path === base : path.startsWith(to);
                return (
                  <Link key={href} href={to} aria-current={active ? "page" : undefined}
                    className={`flex items-center gap-2.5 rounded px-2 py-1.5 ${active ? "bg-white/10 text-white" : "hover:bg-white/5"}`}>
                    <Icon size={15} aria-hidden /> {label}
                  </Link>
                );
              })}
            </div>
          ))}
          <div className="mb-4">
            <p className="px-2 pb-1 font-mono text-[0.6875rem] uppercase tracking-wider text-[#8b95a2]">Planned</p>
            <ul>
              {PLANNED.map((p) => (
                <li key={p} aria-disabled="true" className="flex items-center justify-between px-2 py-1 text-[#7d8793]">
                  {p}<span className="font-mono text-[0.625rem] uppercase">soon</span>
                </li>
              ))}
            </ul>
          </div>
        </nav>
        <div className="border-t border-white/10 px-3 py-3 text-sm">
          <a className="flex items-center gap-2 rounded px-2 py-1.5 hover:bg-white/5"
            href="https://github.com/sage0fsixpath/codevow#readme" target="_blank" rel="noreferrer">
            <BookOpen size={15} aria-hidden /> Documentation
          </a>
          <Link className="flex items-center gap-2 rounded px-2 py-1.5 hover:bg-white/5" href="/app/account">
            <KeyRound size={15} aria-hidden /> Account and sessions
          </Link>
        </div>
      </aside>

      <div className="min-w-0 flex-1">
        <header className="sticky top-0 z-10 flex items-center gap-3 border-b border-line bg-paper/95 px-4 py-2 backdrop-blur dark:border-line-d dark:bg-ink/95 md:px-6">
          <Link href={base} className="md:hidden"><Logo /></Link>
          <label className="text-sm">
            <span className="sr-only">Organization</span>
            <select value={org} onChange={(e) => router.push(e.target.value === "__new" ? "/app" : `/app/${e.target.value}`)}
              className="rounded border border-line bg-white px-2 py-1 dark:border-line-d dark:bg-ink-2">
              {me.organizations.map((o) => <option key={o.slug} value={o.slug}>{o.name}</option>)}
              <option value="__new">+ New organization</option>
            </select>
          </label>
          {current ? <span className="hidden font-mono text-xs text-slate dark:text-slate-d sm:inline">role: {current.role}</span> : null}
          <div className="ml-auto flex items-center gap-1">
            <Link href={`${base}/runners#run`}
              className="hidden items-center gap-1.5 rounded bg-signal px-3 py-1.5 text-sm font-medium text-white hover:bg-[#3262c4] sm:inline-flex">
              <ListChecks size={14} aria-hidden /> Run a test
            </Link>
            <ThemeToggle />
            <span className="hidden px-2 text-sm text-slate dark:text-slate-d lg:inline">{me.user.email}</span>
            <SignOut />
          </div>
        </header>
        <nav aria-label="Main" className="flex gap-1 overflow-x-auto border-b border-line px-4 py-1.5 text-sm dark:border-line-d md:hidden">
          {NAV.flatMap((g) => g.items).map(({ href, label }) => (
            <Link key={href} href={base + href} className="whitespace-nowrap rounded px-2 py-1 hover:bg-ink/5">{label}</Link>
          ))}
        </nav>
        <main id="main" className="mx-auto max-w-6xl px-4 py-6 md:px-6">{children}</main>
      </div>
    </div>
  );
}
