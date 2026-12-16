"""Exports of a stored results.json: JUnit XML, Markdown, SARIF 2.1.0."""
from __future__ import annotations

import json
import os
import xml.etree.ElementTree as ET
from pathlib import Path

from . import __version__

FAILURE = {"confirmed_regression"}
ERROR = {"environment_failure", "inconclusive", "flaky"}
SARIF_LEVEL = {"confirmed_regression": "error", "flaky": "warning", "existing_baseline_failure": "warning",
               "potential_behavioral_difference": "warning", "environment_failure": "note",
               "inconclusive": "note", "intentional_change": "note"}


def _title(f: dict, package: str) -> str:
    return f"{f['id']} {f['classification'].replace('_', ' ')}: {package}=={f['sdk_version']} {f['signature']}"


def to_junit(r: dict) -> str:
    findings = r["findings"]
    # Fail exactly what the release policy blocks (exceptions, unsupported versions already applied).
    blocking = set(r["policy_evaluation"]["blocking"]) if "policy_evaluation" in r else {
        f["id"] for f in findings if f["classification"] in FAILURE}
    suite = ET.Element("testsuite", name=f"codevow.{r['project']}", tests=str(len(findings) + len(r["environments"])),
                       failures=str(len(blocking)),
                       errors=str(sum(f["classification"] in ERROR for f in findings)))
    for env in r["environments"]:
        mine = [f for f in findings if f["sdk_version"] == env["sdk_version"]]
        ET.SubElement(suite, "testcase", classname=f"codevow.{r['package']}", name=f"{env['sdk_version']} executed "
                      f"{r['summary']['cases']} cases ({len(mine)} findings)")
    for f in findings:
        tc = ET.SubElement(suite, "testcase", classname=f"codevow.{r['package']}.{f['sdk_version']}",
                           name=_title(f, r["package"]))
        body = f["explanation"] + "\n\nReduced response:\n" + json.dumps(f.get("reduced"), indent=2)
        if f["id"] in blocking:
            ET.SubElement(tc, "failure", message=f["signature"], type=f["classification"]).text = body
        elif f["classification"] in ERROR:
            ET.SubElement(tc, "error", message=f["signature"], type=f["classification"]).text = body
        else:
            ET.SubElement(tc, "system-out").text = body
    ET.indent(suite)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(suite, encoding="unicode") + "\n"


def _cell(v) -> str:
    return str(v).replace("|", "\\|").replace("\n", " ")


def to_markdown(r: dict) -> str:
    rec = r["recommendation"].replace("_", " ")
    lines = [f"## Codevow: {_cell(r['project'])}", "",
             f"**Recommendation: {rec}** · {r['summary']['cases']} cases · {len(r['environments'])} SDK versions · "
             f"run `{r['run_id']}` · seed {r['seed']}", ""]
    for key, label in (("replay", "Replay of"), ("baseline_comparison", "Compared with baseline run")):
        if r.get(key):
            c = r[key]
            lines += [f"{label} `{c['of']}`: {len(c['new'])} new, {len(c['resolved'])} resolved, "
                      f"{len(c['persisting'])} persisting.", ""]
    ev = r.get("policy_evaluation")
    if ev:
        lines += [f"- {_cell(x['finding'])}: exception by {_cell(x['owner'])} until {x['expires']}: {_cell(x['reason'])}"
                  for x in ev["exceptions_applied"]]
        lines += [f"- **{_cell(x['finding'])}: exception by {_cell(x['owner'])} expired {x['expired']}; it no longer applies**"
                  for x in ev["exceptions_expired"]]
        if ev["exceptions_applied"] or ev["exceptions_expired"]:
            lines.append("")
    if not r["findings"]:
        lines += ["No findings under the tested conditions.", ""]
    else:
        lines += ["| Finding | Classification | Severity | SDK version | Signature | Cases |", "|---|---|---|---|---|---|"]
        lines += [f"| {f['id']} | {f['classification'].replace('_', ' ')} | {f['severity']} | {_cell(f['sdk_version'])} "
                  f"| `{_cell(f['signature'])}` | {len(f['case_ids'])} |" for f in r["findings"]]
        lines.append("")
        for f in r["findings"]:
            if f.get("reduced") is not None:
                lines += [f"<details><summary>{f['id']}: reduced response</summary>", "", "```json",
                          json.dumps(f["reduced"], indent=2, ensure_ascii=False), "```", "", "</details>", ""]
    an = (r.get("intelligence") or {}).get("analysis")
    if an and an.get("root_causes"):
        lines += ["**Root causes** (cases per SDK version):", ""]
        lines += [f"- `{_cell(rc['cause'])}`: " + ", ".join(f"{_cell(v)} ({n})" for v, n in rc["versions"].items())
                  for rc in an["root_causes"][:10]]
        lines += ([f"- ... {len(an['root_causes']) - 10} more"] if len(an["root_causes"]) > 10 else []) + [""]
    if an and an["unexercised_risky_changes"]:
        lines += ["**Not exercised by this run:** " + ", ".join(
            f"`{_cell(c['path'])}` ({c['kind'].replace('_', ' ')})" for c in an["unexercised_risky_changes"]), ""]
    if an:
        lines += [f"- {_cell(g['note'])}" for g in an["groups"]] + ([""] if an["groups"] else [])
    lines += ["Environments: " + ", ".join(f"`{_cell(r['package'])}=={_cell(e['sdk_version'])}` {e['status']}"
                                           for e in r["environments"]), "",
              "_Evidence from actual SDK execution. A clean run is not a guarantee of compatibility._", ""]
    return "\n".join(lines)


def to_sarif(r: dict, root: str | Path | None = None) -> str:
    root = Path(root or os.getcwd()).resolve()
    contract = Path(r["contracts"]["candidate"]["path"]).resolve()
    try:
        uri = contract.relative_to(root).as_posix()
    except ValueError:
        uri = contract.as_uri()
    rules = sorted({f["classification"] for f in r["findings"]})
    results = [{
        "ruleId": f["classification"],
        "level": SARIF_LEVEL[f["classification"]],
        "message": {"text": f"{_title(f, r['package'])}. {f['explanation']}"},
        "locations": [{"physicalLocation": {"artifactLocation": {"uri": uri}, "region": {"startLine": 1}}}],
        "partialFingerprints": {"codevowFindingId": f["id"]},
    } for f in r["findings"]]
    doc = {"$schema": "https://json.schemastore.org/sarif-2.1.0.json", "version": "2.1.0", "runs": [{
        "tool": {"driver": {"name": "Codevow", "version": __version__, "rules": [
            {"id": rid, "shortDescription": {"text": rid.replace("_", " ")}} for rid in rules]}},
        "results": results}]}
    return json.dumps(doc, indent=2)


FORMATS = {"junit": (to_junit, "junit.xml"), "markdown": (to_markdown, "summary.md"), "sarif": (to_sarif, "codevow.sarif")}
