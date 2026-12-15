import type { Metadata } from "next";
import { SiteFooter, SiteHeader } from "@/components/marketing";

export const metadata: Metadata = { title: "Security", description: "How Codevow handles your code, results and accounts." };

const SECTIONS: [string, string[]][] = [
  ["Your SDK code", [
    "SDKs and adapters run only on machines you control: your laptop or your CI. The hosted service never executes them.",
    "Each SDK version runs in its own interpreter with a minimal set of environment variables, so tokens in your shell do not reach it.",
    "Outbound network calls are blocked inside that interpreter on a best-effort basis. Native code can bypass this: it is not a sandbox. Only run SDK versions you would install yourself.",
  ]],
  ["What gets uploaded", [
    "Nothing, unless you run codevow upload. The free CLI works without an account.",
    "By default an upload contains the run summary and the evidence for each finding. The full set of generated responses stays on your runner unless you opt in.",
    "Error messages and logs are scanned for common secret formats (tokens, keys, passwords, connection strings) and redacted before they are written or uploaded.",
  ]],
  ["Accounts and access", [
    "Passwords are hashed with scrypt. Sessions use HttpOnly, SameSite cookies, and every state-changing request needs a per-session CSRF token.",
    "Every organization-scoped request is checked on the server against your membership and role. Records from other organizations return “not found”.",
    "Runner tokens are shown once, stored only as hashes, can be limited to one project, and can be revoked at any time.",
    "Membership, runner and upload events are recorded in an audit log visible to owners and admins.",
  ]],
  ["What we do not claim", [
    "Codevow holds no SOC 2, ISO 27001 or other certification.",
    "A clean run means no incompatibility was observed for the generated cases. It is not a guarantee.",
  ]],
];

export default function Security() {
  return (
    <>
      <SiteHeader />
      <main className="mx-auto max-w-3xl px-5 py-14">
        <h1 className="font-display text-4xl font-semibold tracking-tight">Security</h1>
        <p className="mt-3 text-slate dark:text-slate-d">How Codevow handles your code, your results and your account.</p>
        {SECTIONS.map(([title, items]) => (
          <section key={title} className="mt-10">
            <h2 className="font-display text-xl font-semibold">{title}</h2>
            <ul className="mt-3 list-disc space-y-2 pl-5 leading-relaxed">{items.map((i) => <li key={i}>{i}</li>)}</ul>
          </section>
        ))}
        <section id="disclosure" className="mt-10 rounded-md border border-line p-5 dark:border-line-d">
          <h2 className="font-display text-xl font-semibold">Reporting a vulnerability</h2>
          <p className="mt-2 leading-relaxed">
            Please do not open a public issue. Use GitHub&apos;s private vulnerability reporting on the Codevow repository,
            with steps to reproduce and the affected version. We acknowledge reports within 5 working days and ask for
            90 days before public disclosure.
          </p>
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
