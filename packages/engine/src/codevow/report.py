"""Self-contained HTML report. Every dynamic value is escaped; no scripts, no external assets."""
from __future__ import annotations

import json
from html import escape

LABELS = {
    "block": "BLOCK according to policy",
    "review_required": "REVIEW REQUIRED",
    "insufficient_evidence": "INSUFFICIENT EVIDENCE",
    "safe_under_tested_conditions": "SAFE under tested conditions",
}

CSS = """
:root{--fg:#1d232b;--muted:#5b6673;--bg:#fff;--line:#d9dee4;--pass:#1f7a3f;--fail:#b42318;--warn:#a15c00;--blue:#2d5bd7}
@media (prefers-color-scheme:dark){:root{--fg:#e6e9ed;--muted:#a3adb8;--bg:#15191e;--line:#2c333b;--pass:#5cc98a;--fail:#ff7b72;--warn:#e3a23b;--blue:#7d9cff}}
body{font:14px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;color:var(--fg);background:var(--bg);max-width:1120px;margin:2rem auto;padding:0 1rem}
h1{font-size:1.4rem;margin:0 0 .25rem}h2{font-size:1.1rem;margin-top:2rem;border-bottom:1px solid var(--line);padding-bottom:.25rem}
h3{font-size:1rem;margin:1.5rem 0 .25rem}
.muted{color:var(--muted)}table{border-collapse:collapse;width:100%;margin:.5rem 0}
th,td{border:1px solid var(--line);padding:.3rem .5rem;text-align:left;vertical-align:top}th{font-weight:600}
code,pre{font:12px/1.4 ui-monospace,SFMono-Regular,Consolas,monospace}pre{background:color-mix(in srgb,var(--line) 35%,transparent);padding:.6rem;overflow:auto;margin:.25rem 0}
.PASS{color:var(--pass)}.FAIL{color:var(--fail)}.WARN,.INCONCLUSIVE{color:var(--warn)}
.verdict{display:inline-block;border:2px solid currentColor;padding:.25rem .6rem;font-weight:700;margin:.5rem 0}
.block{color:var(--fail)}.review_required,.insufficient_evidence{color:var(--warn)}.safe_under_tested_conditions{color:var(--pass)}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:1rem}@media(max-width:800px){.grid{grid-template-columns:1fr}}
"""


def _e(v) -> str:
    return escape(str(v), quote=True)


def _json(v) -> str:
    return f"<pre>{_e(json.dumps(v, indent=2, ensure_ascii=False, sort_keys=True))}</pre>"


def _status(kind: str) -> str:
    label = {"ok": "PASS", "error": "FAIL", "timeout": "INCONCLUSIVE", "crash": "INCONCLUSIVE"}.get(kind, "NOT TESTED")
    return f'<span class="{label.replace(" ", "")}">{label}</span>'


def render(results: dict) -> str:
    r = results
    versions = [e["sdk_version"] for e in r["environments"]]
    out = [f"<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
           f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
           f"<title>Codevow report: {_e(r['project'])}</title><style>{CSS}</style></head><body><main>",
           f"<h1>Compatibility report: {_e(r['project'])}</h1>",
           f"<p class='muted'>Run {_e(r['run_id'])} · {_e(r['started_at'])} · Codevow {_e(r['codevow_version'])} · "
           f"seed {_e(r['seed'])} · {_e(r['operation'])}</p>",
           "<h2>Executive summary</h2>",
           f"<p class='verdict {_e(r['recommendation'])}'>{_e(LABELS[r['recommendation']])}</p>"]
    counts = r["summary"]["by_classification"]
    out.append("<ul>" + "".join(f"<li>{_e(k.replace('_', ' '))}: <strong>{_e(v)}</strong></li>"
                                 for k, v in sorted(counts.items())) + "</ul>" if counts else "<p>No findings.</p>")
    out.append(f"<p>{_e(r['summary']['cases'])} schema-valid cases × {len(versions)} SDK versions; "
               f"{_e(r['summary']['executions'])} executions including repeats and reduction. Evidence below comes from actual SDK execution; "
               "recommendations are derived from it by fixed rules.</p>")

    ev = r.get("policy_evaluation")
    if ev:
        out.append(f"<h2>Release policy evaluation</h2><p>Policy v{_e(ev['policy_version'])}, evaluated "
                   f"{_e(ev['evaluated_on'])}: <strong>{_e(ev['decision'].replace('_', ' '))}</strong></p><ul>")
        for key, label in (("blocking", "Blocking"), ("review", "Needs review"), ("inconclusive", "Inconclusive"),
                           ("unsupported_versions", "Ignored: version not supported"),
                           ("known_in_baseline", "Already present on the baseline run")):
            if ev[key]:
                out.append(f"<li>{label}: {_e(', '.join(ev[key]))}</li>")
        for x in ev["exceptions_applied"]:
            out.append(f"<li>Exception applied to {_e(x['finding'])}: {_e(x['reason'])} (owner {_e(x['owner'])}, "
                       f"expires {_e(x['expires'])})</li>")
        for x in ev["exceptions_expired"]:
            out.append(f"<li class=FAIL>Expired exception for {_e(x['finding'])} (owner {_e(x['owner'])}, "
                       f"expired {_e(x['expired'])}) no longer applies</li>")
        out.append("</ul>")
    for key, label in (("baseline_comparison", "Compared with baseline run"), ("replay", "Replay of run")):
        c = r.get(key)
        if c:
            out.append(f"<p>{label} {_e(c['of'])}: {len(c['new'])} new, {len(c['resolved'])} resolved, "
                       f"{len(c['persisting'])} persisting.</p>")

    out.append("<h2>Environments</h2><table><tr><th>SDK version</th><th>Status</th><th>Runtime</th>"
               "<th>Source</th><th>Artifact sha256</th><th>Dependencies</th></tr>")
    for env in r["environments"]:
        status = (_e(env["status"]) if env["status"] == "ready" else
                  f"<span class=FAIL>{_e(env['status'])}</span><pre>{_e(env['error'][-1500:])}</pre>")
        out.append(f"<tr><td>{_e(r['package'])}=={_e(env['sdk_version'])}</td><td>{status}</td>"
                   f"<td>{_e(env['runtime'])}</td><td><code>{_e(env['source'])}</code></td>"
                   f"<td><code>{_e(env['artifact_sha256'][:16])}</code></td><td><code>{_e(' '.join(env['freeze']))}</code></td></tr>")
    out.append("</table>")

    out.append("<h2>Contracts and coverage</h2><table><tr><th>Role</th><th>File</th><th>Dialect</th><th>sha256</th>"
               "<th>Coverage tags exercised</th><th>Not targeted by generator</th></tr>")
    for role, c in r["contracts"].items():
        uns = "<ul>" + "".join(f"<li><code>{_e(u)}</code></li>" for u in c["unsupported"]) + "</ul>" if c["unsupported"] else "none"
        out.append(f"<tr><td>{_e(role)}</td><td><code>{_e(c['path'])}</code></td><td>{_e(c['kind'])}</td>"
                   f"<td><code>{_e(c['sha256'][:16])}</code></td><td>{len(r['coverage'].get(role, []))}</td><td>{uns}</td></tr>")
    out.append(f"</table><p class='muted'>{_e(r['summary']['invalid_filtered'])} generated values were rejected by "
               "the schema validator and never executed. Coverage is not exhaustive.</p>")

    out.append("<h2>Compatibility matrix</h2><p class='muted'>Cells: passed / failed / inconclusive. "
               "Rows are SDK versions, columns group cases by which contract allows them.</p>"
               "<table><tr><th>SDK version</th>")
    groups = [("both", "Valid under both contracts"), ("baseline_only", "Baseline only"),
              ("candidate_only", "Candidate only (contract difference)")]
    out += [f"<th>{_e(label)}</th>" for _, label in groups] + ["</tr>"]
    for v in versions:
        out.append(f"<tr><th>{_e(v)}</th>")
        for g, _ in groups:
            cell = r["matrix"].get(v, {}).get(g)
            out.append("<td>no cases in this group</td>" if cell is None else
                       f"<td><span class=PASS>{cell['ok']} passed</span> / <span class=FAIL>{cell['error']} failed</span>"
                       f" / <span class=INCONCLUSIVE>{cell['other']} inconclusive</span></td>")
        out.append("</tr>")
    out.append("</table>")

    out.append("<h2>Findings</h2>")
    if not r["findings"]:
        out.append("<p>No findings under the tested conditions.</p>")
    for f in r["findings"]:
        out.append(f"<h3 id='{_e(f['id'])}'>{_e(f['id'])}: {_e(f['classification'].replace('_', ' '))} "
                   f"({_e(f['severity'])}) in {_e(r['package'])}=={_e(f['sdk_version'])}</h3>")
        out.append(f"<p>{_e(f['explanation'])}</p><table>"
                   f"<tr><th>Signature</th><td><code>{_e(f['signature'])}</code></td></tr>"
                   f"<tr><th>Cause</th><td>{_e(f['cause'])}</td></tr>"
                   f"<tr><th>Affected cases</th><td>{len(f['case_ids'])}</td></tr>"
                   f"<tr><th>Reproducible</th><td>{_e(f['reproducible'])} "
                   f"{'(' + _e(len(f['repeat_signatures'])) + ' repeats)' if f['repeat_signatures'] else ''}</td></tr>")
        if f["exception_reason"]:
            out.append(f"<tr><th>Expected difference</th><td>{_e(f['exception_reason'])}</td></tr>")
        if f["regression_test"]:
            ver = ", ".join(f"{k}: {'passes' if ok else 'fails'}" for k, ok in f["regression_verification"].items())
            out.append(f"<tr><th>Regression test</th><td><code>{_e(f['regression_test'])}</code><br>verified: {_e(ver)} "
                       f"({'matches the observed outcomes' if f.get('regression_reproduces') else 'DOES NOT match the observed outcomes'})</td></tr>")
        out.append("</table>")
        rep = r["cases"].get(f["representative"])
        if rep is not None:
            out.append("<div class='grid'><div><strong>Original failing response</strong>" + _json(rep["body"]) + "</div>")
            if f["reduced"] is not None:
                red = f["reduction"]
                out.append(f"<div><strong>Reduced response</strong> <span class='muted'>({_e(red.get('steps'))} steps, "
                           f"{_e(red.get('executions'))} executions{', budget exhausted' if red.get('budget_exhausted') else ''}; "
                           f"smallest found, not proven minimal)</span>" + _json(f["reduced"]) + "</div>")
            out.append("</div>")
            out.append("<table><tr><th>SDK version</th><th>Original</th><th>Detail</th><th>Reduced</th></tr>")
            for v in versions:
                o = rep["outcomes"].get(v)
                red_o = f["reduced_outcomes"].get(v)
                detail = (o.get("error", {}).get("message", "") if o and o["kind"] != "ok"
                          else json.dumps(o.get("observations"), ensure_ascii=False) if o else "")
                out.append(f"<tr><td>{_e(v)}</td><td>{_status(o['kind'] if o else '')}</td>"
                           f"<td><pre>{_e(detail[:1500])}</pre></td><td>{_status(red_o['kind']) if red_o else '-'}</td></tr>")
            out.append("</table>")

    out.append("<h2>Reproduction</h2><pre>" + _e(r["reproduce"]) + "</pre>")
    out.append("<h2>Limitations</h2><ul>" + "".join(f"<li>{_e(x)}</li>" for x in r["limitations"]) + "</ul>")
    out.append("</main></body></html>")
    return "\n".join(out)
