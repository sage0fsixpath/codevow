"""Deterministic analysis of a run. No model, no randomness: same inputs, same output.

- contract_changes: what changed between the baseline and candidate response schema, with the risk
  each change carries for clients, and whether the run actually exercised it.
- triggers: for each failure, the exact places where its reduced response leaves the baseline contract.
- groups: findings that share failure components (a combined failure points at its single parts).
- priority: a transparent ordering score (experimental), formula included in the output.
"""
from __future__ import annotations

import math
import re

from jsonschema import Draft202012Validator

RISK = "may_break_clients"
SAFE = "usually_safe"


# ------------------------------------------------------------------ schema diff

def _flat(s) -> dict:
    """Union view of a schema node: types, enum, properties, required, items, bounds (merging oneOf/anyOf/allOf)."""
    out = {"types": set(), "enum": None, "props": {}, "required": set(), "items": None, "bounds": {},
           "additional": True}
    if not isinstance(s, dict):
        return out
    branches = [s] + [b for k in ("oneOf", "anyOf", "allOf") for b in s.get(k, []) if isinstance(b, dict)]
    for b in branches:
        t = b.get("type")
        out["types"] |= set([t] if isinstance(t, str) else t or [])
        if "enum" in b:
            out["enum"] = (out["enum"] or set()) | {repr(v) for v in b["enum"]}
            out["types"] |= {_json_type(v) for v in b["enum"]}
        if "const" in b:
            out["enum"] = (out["enum"] or set()) | {repr(b["const"])}
        for k, v in b.get("properties", {}).items():
            out["props"].setdefault(k, v)
        out["required"] |= set(b.get("required", []))
        if "items" in b and out["items"] is None:
            out["items"] = b["items"]
        for k in ("minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "minLength", "maxLength",
                  "minItems", "maxItems"):
            if k in b:
                out["bounds"][k] = b[k]
        if b.get("additionalProperties") is False:
            out["additional"] = False
    if "integer" in out["types"] and "number" in out["types"]:
        out["types"].discard("integer")
    return out


def _json_type(v) -> str:
    return {bool: "boolean", int: "integer", float: "number", str: "string", type(None): "null",
            list: "array", dict: "object"}.get(type(v), "string")


_EXAMPLE = {"string": "\"text\"", "integer": "1", "number": "1.5", "boolean": "true", "null": "null",
            "object": "{}", "array": "[]"}
# A bound only matters for the types it constrains.
_BOUND_TYPES = {"minimum": {"integer", "number"}, "maximum": {"integer", "number"}, "exclusiveMinimum": {"integer", "number"},
                "exclusiveMaximum": {"integer", "number"}, "minLength": {"string"}, "maxLength": {"string"},
                "minItems": {"array"}, "maxItems": {"array"}}
_LOOSER = {"minimum": -1, "exclusiveMinimum": -1, "minLength": -1, "minItems": -1,
           "maximum": 1, "exclusiveMaximum": 1, "maxLength": 1, "maxItems": 1}


def contract_changes(base: dict, cand: dict, path: str = "$") -> list[dict]:
    b, c = _flat(base), _flat(cand)
    out: list[dict] = []

    def add(kind, risk, detail, at=path):
        out.append({"path": at, "kind": kind, "risk": risk, "detail": detail})

    added, removed = c["types"] - b["types"], b["types"] - c["types"]
    if "number" in c["types"]:
        removed.discard("integer")  # number includes integer: not a narrowing
    if b["types"] and "null" in added:
        add("nullable_added", RISK, "may now be null")
    if b["types"] and added - {"null"}:
        ts = sorted(added - {"null"})
        add("type_widened", RISK, f"may now also be {', '.join(ts)} (e.g. {_EXAMPLE.get(ts[0], '...')})")
    if b["types"] and removed:
        add("type_narrowed", SAFE, f"no longer {', '.join(sorted(removed))}")
    if b["enum"] is not None and c["enum"] is not None:
        if c["enum"] - b["enum"]:
            add("enum_values_added", RISK, f"new values {', '.join(sorted(c['enum'] - b['enum']))}")
        if b["enum"] - c["enum"]:
            add("enum_values_removed", SAFE, f"values no longer sent: {', '.join(sorted(b['enum'] - c['enum']))}")
    elif b["enum"] is not None and c["enum"] is None:
        add("enum_removed", RISK, "was a fixed set of values, now any value of its type")
    for k in sorted(set(b["bounds"]) | set(c["bounds"])):
        bv, cv = b["bounds"].get(k), c["bounds"].get(k)
        if bv == cv or not (_BOUND_TYPES[k] & (b["types"] | {"number"} if "integer" in b["types"] else b["types"])):
            continue  # unchanged, or the bound applies only to a type the baseline never allowed
        looser = cv is None or (bv is not None and (cv - bv) * _LOOSER[k] > 0)
        add("constraint_relaxed" if looser else "constraint_tightened", RISK if looser else SAFE,
            f"{k}: {bv} -> {cv if cv is not None else 'none'}")
    if not b["additional"] and c["additional"]:
        add("additional_properties_allowed", RISK, "unknown fields may now appear")

    for k in sorted(set(b["props"]) | set(c["props"])):
        p = f"{path}.{k}"
        if k not in c["props"]:
            add("property_removed", RISK, "no longer documented; clients reading it may fail", p)
        elif k not in b["props"]:
            add("property_added", SAFE if k not in c["required"] else RISK,
                "new required field" if k in c["required"] else "new optional field", p)
        else:
            if k in b["required"] and k not in c["required"]:
                add("field_now_optional", RISK, "may now be missing", p)
            elif k not in b["required"] and k in c["required"]:
                add("field_now_required", SAFE, "now always present", p)
            out += contract_changes(b["props"][k], c["props"][k], p)
    if b["items"] is not None and c["items"] is not None:
        out += contract_changes(b["items"], c["items"], f"{path}[]")
    return out


# ------------------------------------------------------------------ triggers and coverage

def _jpath(parts) -> str:
    return "$" + "".join(f"[]" if isinstance(p, int) else f".{p}" for p in parts)


def triggers(body, baseline: Draft202012Validator) -> list[dict]:
    """Where a response leaves the baseline contract. Empty: the baseline already allowed it."""
    out = []
    for e in sorted(baseline.iter_errors(body), key=lambda e: list(map(str, e.absolute_path))):
        at = _jpath(e.absolute_path)
        if e.validator == "required":
            missing = re.findall(r"'([^']+)' is a required property", e.message)
            at = f"{at}.{missing[0]}" if missing else at
            problem = "missing (baseline required it)"
        elif e.validator == "additionalProperties":
            # reported at the parent object; point at each unexpected field instead
            names = re.findall(r"'([^']+)'", e.message.split("(", 1)[-1])
            for n in names:
                out.append({"path": f"{at}.{n}", "problem": "field the baseline contract did not allow"})
            continue
        else:
            problem = f"{e.validator}: {e.message[:200]}"
        out.append({"path": at, "problem": problem})
    return out


def coverage(changes: list[dict], cases, baseline: Draft202012Validator) -> list[dict]:
    """Mark each risky change as exercised if some candidate-only case leaves the baseline at that path."""
    hit = set()
    for c in cases:
        if c.contract_difference:
            hit |= {t["path"] for t in triggers(c.body, baseline)}
    out = []
    for ch in changes:
        exercised = ch["path"] in hit or any(h.startswith(ch["path"] + ".") or h.startswith(ch["path"] + "[")
                                             for h in hit)
        out.append({**ch, "exercised": exercised if ch["risk"] == RISK else None})
    return out


# ------------------------------------------------------------------ grouping and priority

def components(signature: str) -> list[str]:
    """`Type[a;b]` (adapter-provided) -> [a, b]. Other signatures are one component."""
    m = re.match(r"^[^\[]*\[(.+)\]$", signature)
    return sorted(m.group(1).split(";")) if m else [signature]


def groups(findings: list[dict]) -> list[dict]:
    out = []
    by_version: dict[str, list[dict]] = {}
    for f in findings:
        if f["classification"] in ("confirmed_regression", "existing_baseline_failure", "flaky"):
            by_version.setdefault(f["sdk_version"], []).append(f)
    for version, fs in sorted(by_version.items()):
        singles = {components(f["signature"])[0]: f["id"] for f in fs if len(components(f["signature"])) == 1}
        for f in fs:
            parts = components(f["signature"])
            if len(parts) > 1 and all(p in singles for p in parts):
                out.append({"sdk_version": version, "finding": f["id"], "combines": [singles[p] for p in parts],
                            "note": f"{f['id']} is the failures of {' and '.join(singles[p] for p in parts)} "
                                    "occurring in the same response; it is expected to disappear when those are fixed."})
    return out


def root_causes(findings: list[dict]) -> list[dict]:
    """One row per failure component across all findings and SDK versions, widest first.

    A finding's signature can combine several causes; this shows each cause once, with the versions it
    affects. Adapter-defined signatures that are not `Type[a;b]` count as one cause each.
    """
    rows: dict[str, dict] = {}
    for f in findings:
        if f["classification"] not in ("confirmed_regression", "existing_baseline_failure", "flaky"):
            continue
        for c in components(f["signature"]):
            if c.startswith("+") and c.endswith("more"):
                continue
            r = rows.setdefault(c, {"cause": c, "versions": {}, "findings": [], "classifications": set()})
            r["versions"][f["sdk_version"]] = r["versions"].get(f["sdk_version"], 0) + len(f["case_ids"])
            r["findings"].append(f["id"])
            r["classifications"].add(f["classification"])
    out = [{**r, "classifications": sorted(r["classifications"])} for r in rows.values()]
    return sorted(out, key=lambda r: (-sum(r["versions"].values()), r["cause"]))


SEVERITY_WEIGHT = {"high": 3, "medium": 2, "low": 1, "info": 0.5}
PRIORITY_FORMULA = "severity_weight x (1 + log10(affected_cases)) x (1.5 if reproducible else 1) x (0.5 if combined else 1)"


def priority(findings: list[dict], grouped: list[dict]) -> list[dict]:
    """Experimental ordering aid. It is not a probability and not a measure of business impact."""
    combined = {g["finding"] for g in grouped}
    rows = []
    for f in findings:
        score = SEVERITY_WEIGHT.get(f["severity"], 1) * (1 + math.log10(max(len(f["case_ids"]), 1)))
        score *= 1.5 if f.get("reproducible") else 1
        score *= 0.5 if f["id"] in combined else 1
        rows.append({"finding": f["id"], "score": round(score, 2)})
    return sorted(rows, key=lambda r: (-r["score"], r["finding"]))


def analyze(contracts: dict, cases, findings: list[dict], case_bodies: dict) -> dict:
    """Everything above for one run. `findings` are result dicts (after reduction)."""
    base_v = contracts["baseline"].validator()
    changes = coverage(contract_changes(contracts["baseline"].schema, contracts["candidate"].schema), cases, base_v)
    trig = {}
    for f in findings:
        body = f.get("reduced") if f.get("reduced") is not None else case_bodies.get(f.get("representative"))
        if body is not None and f["classification"] != "environment_failure":
            trig[f["id"]] = triggers(body, base_v)
    grouped = groups(findings)
    # Execution overrules the static rating: a "usually safe" change where real failures start.
    failing = {f["id"]: f for f in findings if f["classification"] in ("confirmed_regression", "flaky")}
    for ch in changes:
        hits = sorted(fid for fid, ts in trig.items() if fid in failing
                      and any(t["path"] == ch["path"] or t["path"].startswith(ch["path"] + ".") for t in ts))
        if hits:
            ch["failing_findings"] = hits
            if ch["risk"] == SAFE:
                ch["contradicted_by_execution"] = True
    return {
        "root_causes": root_causes(findings),
        "contract_changes": changes,
        "unexercised_risky_changes": [c for c in changes if c["exercised"] is False],
        "triggers": trig,
        "groups": grouped,
        "priority": {"formula": PRIORITY_FORMULA, "experimental": True, "order": priority(findings, grouped)},
    }
