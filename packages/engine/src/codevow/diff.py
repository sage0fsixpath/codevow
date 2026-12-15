"""Differential comparison and classification. Pure functions over observed results."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field

from .generate import Case

SEVERITY = {
    "confirmed_regression": "high",
    "flaky": "medium",
    "existing_baseline_failure": "medium",
    "potential_behavioral_difference": "medium",
    "environment_failure": "info",
    "inconclusive": "info",
    "intentional_change": "info",
}


@dataclass
class Finding:
    id: str
    classification: str
    sdk_version: str
    signature: str
    case_ids: list[str]
    cause: str = ""                  # contract-change | sdk-change | environment | ...
    severity: str = ""
    representative: str = ""          # case id
    observation_key: str = ""         # for behavioural differences
    reproducible: bool | None = None
    repeat_signatures: list[str] = field(default_factory=list)
    reduced: object = None
    reduction: dict = field(default_factory=dict)
    reduced_outcomes: dict = field(default_factory=dict)
    regression_test: str = ""
    regression_verification: dict = field(default_factory=dict)  # version -> test passed
    regression_reproduces: bool | None = None  # test fails exactly where the reduced case failed
    explanation: str = ""
    exception_reason: str = ""

    def __post_init__(self):
        self.severity = self.severity or SEVERITY[self.classification]


def finding_id(*parts) -> str:
    return "CV-" + hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:8].upper()


def _equal(a, b, tol: float) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b if tol == 0 else abs(a - b) <= tol
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_equal(a[k], b[k], tol) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_equal(x, y, tol) for x, y in zip(a, b))
    return type(a) is type(b) and a == b


def observation_diff(a: dict, b: dict, tol: float = 0, ignore=()) -> list[str]:
    """Top-level observation keys whose values differ (missing on one side counts as different)."""
    keys = (set(a) | set(b)) - set(ignore)
    return sorted(k for k in keys if k not in a or k not in b or not _equal(a[k], b[k], tol))


def _expected(policy: dict, version: str, signature: str = "", observation: str = ""):
    for rule in policy.get("expected_differences") or []:
        if str(rule.get("sdk_version", version)) != version:
            continue
        if observation and rule.get("observation") == observation:
            return rule.get("reason", "expected difference")
        if signature and rule.get("signature_contains") and rule["signature_contains"] in signature:
            return rule.get("reason", "expected difference")
    return None


def classify(op: str, versions: list[str], env_status: dict[str, str], cases: list[Case],
             outcomes: dict[str, dict[str, dict]], comparison: dict, policy: dict) -> list[Finding]:
    by_id = {c.id: c for c in cases}
    findings: list[Finding] = []

    for v in versions:
        if env_status[v] != "ready":
            findings.append(Finding(finding_id(op, v, "env"), "environment_failure", v,
                                    f"environment:{env_status[v]}", [], cause="environment"))
            continue
        groups: dict[tuple[str, str], list[str]] = {}
        for cid, r in outcomes[v].items():
            if r["kind"] != "ok":
                groups.setdefault((r["kind"], r["error"]["signature"]), []).append(cid)
        for (kind, sig), cids in sorted(groups.items()):
            rep = min(cids, key=lambda c: len(str(by_id[c].body)))
            if kind in ("timeout", "crash"):
                findings.append(Finding(finding_id(op, v, sig), "inconclusive", v, sig, cids,
                                        cause=kind, representative=rep))
                continue
            baseline_cases = [c for c in cids if by_id[c].valid_under.get("baseline")]
            # Only versions that actually ran are evidence; a version whose environment failed proves nothing.
            earlier = [e for e in versions[: versions.index(v)] if env_status[e] == "ready"]
            if not baseline_cases:
                cls, cause = "confirmed_regression", "contract-change"
            elif any(all(outcomes[e][c]["kind"] == "ok" for c in baseline_cases) for e in earlier):
                cls, cause = "confirmed_regression", "sdk-change"
            else:
                cls, cause = "existing_baseline_failure", "pre-existing"
            f = Finding(finding_id(op, v, sig), cls, v, sig, cids, cause=cause, representative=rep)
            reason = _expected(policy, v, signature=sig)
            if reason:
                f.classification, f.severity, f.exception_reason = "intentional_change", "info", reason
            findings.append(f)

    # Behavioural differences: same input, every version succeeded, observations disagree.
    tol, ignore = comparison.get("float_tolerance", 0) or 0, comparison.get("ignore_paths") or []
    ready = [v for v in versions if env_status[v] == "ready"]
    diffs: dict[tuple[str, str], list[str]] = {}
    for c in cases:
        ok = [v for v in ready if outcomes[v][c.id]["kind"] == "ok"]
        # shortcut: always compare against the oldest ready version; diffs between two later versions
        # on a case the oldest one fails are not reported yet.
        if len(ok) < 2 or ok[0] != ready[0]:
            continue
        ref = outcomes[ok[0]][c.id]["observations"]
        for v in ok[1:]:
            for key in observation_diff(ref, outcomes[v][c.id]["observations"], tol, ignore):
                diffs.setdefault((v, key), []).append(c.id)
    for (v, key), cids in sorted(diffs.items()):
        rep = min(cids, key=lambda c: len(str(by_id[c].body)))
        f = Finding(finding_id(op, v, "obs", key), "potential_behavioral_difference", v,
                    f"observation:{key}", cids, cause=f"differs from {ready[0]}",
                    representative=rep, observation_key=key)
        reason = _expected(policy, v, observation=key)
        if reason:
            f.classification, f.severity, f.exception_reason = "intentional_change", "info", reason
        findings.append(f)
    return findings


def recommend(findings: list[Finding], policy: dict) -> str:
    kinds = {f.classification for f in findings}
    if "confirmed_regression" in kinds and policy.get("block_confirmed_regressions", True):
        return "block"
    if kinds & {"environment_failure", "inconclusive", "flaky"}:
        return "insufficient_evidence"
    if kinds & {"confirmed_regression", "potential_behavioral_difference", "existing_baseline_failure"}:
        return "review_required"
    return "safe_under_tested_conditions"
