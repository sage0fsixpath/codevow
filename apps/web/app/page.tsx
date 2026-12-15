import Link from "next/link";
import { SiteFooter, SiteHeader } from "@/components/marketing";

// Values below are copied from a real run of examples/payment-api (seed 42), not invented.
const MATRIX = [
  { v: "1.0.0", both: [33, 33], diff: [0, 167] },
  { v: "2.0.0", both: [33, 33], diff: [167, 167] },
];

function Cell({ pass, total }: { pass: number; total: number }) {
  const ok = pass === total;
  return (
    <td className="px-3 py-2.5">
      <span className={`inline-flex items-center gap-2 font-mono text-xs ${ok ? "text-pass-text dark:text-pass-d" : "text-fail-text dark:text-fail-d"}`}>
        <span aria-hidden className={`inline-block size-2 rounded-full ${ok ? "bg-pass dark:bg-pass-d" : "bg-fail dark:bg-fail-d"}`} />
        {ok ? "PASS" : "FAIL"} <span className="text-slate dark:text-slate-d">{pass}/{total}</span>
      </span>
    </td>
  );
}

const STEPS = [
  ["Read both contracts", "Your current OpenAPI or JSON Schema and the one you want to release. Remote references are refused."],
  ["Generate valid responses", "Boundary values, every enum and branch, seeded random combinations. Each is checked against the schema before use."],
  ["Run every SDK version", "Each version gets its own environment and decodes the same responses through its real code, with network calls blocked."],
  ["Compare and classify", "Disagreements are grouped by failure signature, repeated to rule out flakiness, and labelled by cause."],
  ["Shrink and export", "Each failure is reduced to a small response that still fails the same way, then written out as a pytest file."],
];

const STATUS = [
  ["Python SDKs, OpenAPI 3.0/3.1 and JSON Schema", "Available"],
  ["CLI, HTML/JSON/JUnit/SARIF reports, regression tests", "Available"],
  ["Release policy with expiring exceptions", "Available"],
  ["GitHub Action", "Available"],
  ["Team workspace, runners, release history, insights", "Alpha"],
  ["JavaScript and TypeScript SDKs", "Alpha"],
  ["Go, Java and C# SDKs", "Planned"],
  ["Contract change analysis and coverage of changes", "Available"],
  ["AI explanations (optional, local models first)", "Experimental"],
  ["Paid plans (billing not active yet)", "Planned"],
];

export default function Home() {
  return (
    <>
      <SiteHeader />
      <main>
        <section className="mx-auto grid max-w-6xl gap-12 px-5 pb-16 pt-14 lg:grid-cols-[1fr_1.1fr] lg:pt-20">
          <div>
            <p className="font-mono text-xs uppercase tracking-[0.18em] text-slate dark:text-slate-d">Software compatibility intelligence</p>
            <h1 className="mt-4 font-display text-5xl font-semibold leading-[1.02] tracking-tight sm:text-6xl">
              Know what breaks<br />before you ship.
            </h1>
            <p className="mt-6 max-w-lg text-lg leading-relaxed text-slate dark:text-slate-d">
              Codevow tests actual SDK behavior across API changes, identifies incompatible versions and generates
              reproducible evidence before releases reach customers.
            </p>
            <div className="mt-8 flex flex-wrap gap-3">
              <Link href="#install" className="rounded bg-signal px-4 py-2.5 font-medium text-white hover:bg-[#3262c4]">Run your first compatibility test</Link>
              <Link href="#evidence" className="rounded border border-line px-4 py-2.5 font-medium hover:bg-ink/5 dark:border-line-d dark:hover:bg-white/5">See a recorded run</Link>
            </div>
            <p className="mt-6 text-sm text-slate dark:text-slate-d">Free CLI. Runs on your machine or in your CI. No account needed.</p>
          </div>

          <figure id="evidence" className="scroll-mt-6 overflow-hidden rounded-lg border border-line bg-white dark:border-line-d dark:bg-ink-2">
            <figcaption className="flex items-center justify-between border-b border-line px-4 py-2 font-mono text-[0.6875rem] uppercase tracking-wider text-slate dark:border-line-d dark:text-slate-d">
              <span>Recorded run · examples/payment-api</span><span>seed 42</span>
            </figcaption>
            <div className="grid grid-cols-2 divide-x divide-line border-b border-line font-mono text-[0.8125rem] dark:divide-line-d dark:border-line-d">
              <div className="p-4">
                <p className="mb-2 text-[0.6875rem] uppercase tracking-wider text-slate dark:text-slate-d">Today</p>
                <pre className="leading-relaxed">{"{\n  \"payment_id\": "}<span className="text-pass-text dark:text-pass-d">&quot;1001&quot;</span>{",\n  \"amount\": 500,\n  \"status\": \"success\"\n}"}</pre>
              </div>
              <div className="p-4">
                <p className="mb-2 text-[0.6875rem] uppercase tracking-wider text-slate dark:text-slate-d">Proposed release</p>
                <pre className="leading-relaxed">{"{\n  \"payment_id\": "}<span className="rounded bg-signal/15 px-0.5 text-signal dark:text-signal-d">1001</span>{",\n  \"amount\": 500,\n  \"status\": \"success\"\n}"}</pre>
              </div>
            </div>
            <p className="px-4 pt-3 text-xs text-slate dark:text-slate-d">Both shapes are valid under the new contract. 200 generated responses, each run through both SDK versions:</p>
            <table className="mx-1 mb-2 w-[calc(100%-0.5rem)] text-sm">
              <thead className="text-left text-xs text-slate dark:text-slate-d">
                <tr><th className="px-3 py-2 font-medium">example-payment-sdk</th><th className="px-3 font-medium">Allowed by both contracts</th><th className="px-3 font-medium">Allowed only by the new one</th></tr>
              </thead>
              <tbody>
                {MATRIX.map((r) => (
                  <tr key={r.v} className="border-t border-line dark:border-line-d">
                    <th scope="row" className="px-3 py-2.5 text-left font-mono font-medium">{r.v}</th>
                    <Cell pass={r.both[0]} total={r.both[1]} />
                    <Cell pass={r.diff[0]} total={r.diff[1]} />
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="border-t border-line bg-ink px-4 py-3 font-mono text-[0.8125rem] leading-relaxed text-[#d6dbe1] dark:border-line-d">
              <p><span className="text-[#8b95a2]">smallest failing response </span>{"{\"amount\":1,\"payment_id\":2,\"status\":\"failed\"}"}</p>
              <p><span className="text-[#8b95a2]">1.0.0 raises </span><span className="text-[#ff8f7c]">ValidationError[payment_id:string_type]</span></p>
              <p><span className="text-[#8b95a2]">wrote </span>test_cv_05c31c27.py <span className="text-[#8b95a2]">· fails on 1.0.0, passes on 2.0.0</span></p>
            </div>
          </figure>
        </section>

        <section id="how" className="border-y border-line bg-white dark:border-line-d dark:bg-ink-2">
          <div className="mx-auto max-w-6xl px-5 py-16">
            <h2 className="font-display text-3xl font-semibold tracking-tight">What happens in a run</h2>
            <p className="mt-2 max-w-2xl text-slate dark:text-slate-d">
              Verdicts come from executing your SDKs, not from predicting what they might do. The same seed gives the same run.
            </p>
            <ol className="mt-10 grid gap-8 md:grid-cols-5">
              {STEPS.map(([t, d], i) => (
                <li key={t} className="border-t-2 border-ink pt-3 dark:border-white">
                  <p className="font-mono text-xs text-slate dark:text-slate-d">Step {i + 1}</p>
                  <h3 className="mt-1 font-display text-lg font-semibold">{t}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-slate dark:text-slate-d">{d}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section className="mx-auto grid max-w-6xl gap-12 px-5 py-16 lg:grid-cols-2">
          <div>
            <h2 className="font-display text-3xl font-semibold tracking-tight">Not every difference is a bug</h2>
            <p className="mt-3 leading-relaxed text-slate dark:text-slate-d">
              Codevow says what it observed and why it labelled it that way. A new SDK that strips whitespace is a
              <em> potential behavioral difference</em> until you decide. A failure that also happened before your
              change is an <em>existing baseline failure</em>, not a regression. An SDK that did not install is an
              <em> environment failure</em>, never a pass.
            </p>
            <p className="mt-3 leading-relaxed text-slate dark:text-slate-d">
              Your release policy turns those labels into a decision: block, review, or ship. Exceptions carry an owner
              and an expiry date, and an expired one stops applying.
            </p>
          </div>
          <div>
            <h2 className="font-display text-3xl font-semibold tracking-tight">Where your code runs</h2>
            <p className="mt-3 leading-relaxed text-slate dark:text-slate-d">
              On your laptop or in your CI. Never on our servers. Each SDK version gets its own interpreter with
              environment variables stripped and outbound network blocked on a best-effort basis. That is isolation
              for dependencies, not a security sandbox, and we say so.
            </p>
            <Link href="/security" className="mt-3 inline-block text-signal underline dark:text-signal-d">Read the security model</Link>
          </div>
        </section>

        <section id="install" className="scroll-mt-6 border-y border-line bg-ink text-[#e8ebef] dark:border-line-d">
          <div className="mx-auto grid max-w-6xl gap-10 px-5 py-16 lg:grid-cols-[1fr_1.4fr]">
            <div>
              <h2 className="font-display text-3xl font-semibold tracking-tight text-white">Try it in five minutes</h2>
              <p className="mt-3 text-[#b6bec8]">
                The repository includes the payment example from the top of this page. It builds two SDK environments
                and reproduces the regression on your machine.
              </p>
            </div>
            <pre className="overflow-auto rounded-lg border border-white/10 bg-black/30 p-5 font-mono text-sm leading-relaxed">{`git clone https://github.com/sage0fsixpath/codevow
cd codevow
python -m venv .venv
.venv/bin/pip install -e packages/engine     # Windows: .venv\\Scripts\\pip
.venv/bin/codevow run examples/payment-api/codevow.yaml`}</pre>
          </div>
        </section>

        <section className="mx-auto max-w-6xl px-5 py-16">
          <h2 className="font-display text-3xl font-semibold tracking-tight">What exists today</h2>
          <p className="mt-2 text-slate dark:text-slate-d">Codevow is alpha software built in the open. This list is kept honest.</p>
          <table className="mt-6 w-full max-w-3xl text-sm">
            <tbody>
              {STATUS.map(([f, s]) => (
                <tr key={f} className="border-t border-line dark:border-line-d">
                  <td className="py-2.5 pr-4">{f}</td>
                  <td className={`py-2.5 text-right font-mono text-xs uppercase tracking-wider ${s === "Planned" || s === "Experimental" ? "text-slate dark:text-slate-d" : "text-pass-text dark:text-pass-d"}`}>{s}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
