"""Release policy: a deterministic function from (findings, policy, date, baseline) to a decision.

Classification (diff.py) says what was observed. Policy says what the team does about it.
"""
from __future__ import annotations

from datetime import date, datetime

POLICY_VERSION = 1
KEYS = {"block_confirmed_regressions", "inconclusive_result", "supported_versions", "expected_differences",
        "exceptions", "block_new_only"}
EXCEPTION_REQUIRED = ("finding", "reason", "owner", "created", "expires")
INCONCLUSIVE = {"environment_failure", "inconclusive", "flaky"}
REVIEW = {"potential_behavioral_difference", "existing_baseline_failure"}
DECISION_ON_INCONCLUSIVE = {"error": "insufficient_evidence", "review": "review_required", "block": "block"}


def validate(policy: dict) -> None:
    """Raise ValueError with a precise message; called while loading the config."""
    unknown = set(policy) - KEYS
    if unknown:
        raise ValueError(f"unknown policy key(s) {sorted(unknown)}; allowed: {sorted(KEYS)}")
    if policy.get("inconclusive_result", "error") not in DECISION_ON_INCONCLUSIVE:
        raise ValueError(f"policy.inconclusive_result must be one of {sorted(DECISION_ON_INCONCLUSIVE)}")
    sv = policy.get("supported_versions")
    if sv is not None and (not isinstance(sv, list) or not sv):
        raise ValueError("policy.supported_versions must be a non-empty list of versions")
    for i, e in enumerate(policy.get("exceptions") or []):
        where = f"policy.exceptions[{i}]"
        missing = [k for k in EXCEPTION_REQUIRED if not isinstance(e, dict) or e.get(k) in (None, "")]
        if missing:
            raise ValueError(f"{where} is missing {missing}; every exception needs {list(EXCEPTION_REQUIRED)}")
        for k in ("created", "expires"):
            if isinstance(e[k], datetime):  # YAML timestamp; expiry is by day
                e[k] = e[k].date()
            if isinstance(e[k], str):  # quoted in YAML
                try:
                    e[k] = date.fromisoformat(e[k])
                except ValueError:
                    pass
            if not isinstance(e[k], date):
                raise ValueError(f"{where}.{k} must be a date (YYYY-MM-DD), got {e[k]!r}")
        if e["expires"] < e["created"]:
            raise ValueError(f"{where} expires before it was created")


def compare(old_findings: list[dict], new_ids) -> dict:
    """Finding IDs are stable (operation + version + signature), so runs compare by ID."""
    old, new = {f["id"] for f in old_findings}, set(new_ids)
    return {"resolved": sorted(old - new), "persisting": sorted(old & new), "new": sorted(new - old)}


def evaluate(findings: list, policy: dict, today: date, baseline_ids: set | None = None) -> dict:
    supported = {str(v) for v in policy.get("supported_versions") or []}
    block_new_only = policy.get("block_new_only", False) and baseline_ids is not None
    ev = {"policy_version": POLICY_VERSION, "evaluated_on": today.isoformat(), "blocking": [], "review": [],
          "inconclusive": [], "exceptions_applied": [], "exceptions_expired": [], "unsupported_versions": [],
          "known_in_baseline": []}

    for f in findings:
        exc = next((e for e in policy.get("exceptions") or []
                    if e["finding"] == f.id and str(e.get("sdk_version", f.sdk_version)) == f.sdk_version), None)
        if exc is not None and exc["expires"] < today:
            ev["exceptions_expired"].append({"finding": f.id, "owner": exc["owner"], "expired": exc["expires"].isoformat()})
            exc = None  # an expired exception never suppresses a finding
        if exc is not None:
            f.exception_reason = f"{exc['reason']} (owner {exc['owner']}, expires {exc['expires'].isoformat()})"
            ev["exceptions_applied"].append({"finding": f.id, "owner": exc["owner"], "reason": exc["reason"],
                                             "expires": exc["expires"].isoformat(),
                                             "approved_by": exc.get("approved_by", [])})
            continue
        if supported and f.sdk_version not in supported:
            ev["unsupported_versions"].append(f.id)
            continue
        if f.classification == "confirmed_regression":
            if block_new_only and f.id in baseline_ids:
                ev["known_in_baseline"].append(f.id)
                ev["review"].append(f.id)
            else:
                ev["blocking" if policy.get("block_confirmed_regressions", True) else "review"].append(f.id)
        elif f.classification in INCONCLUSIVE:
            ev["inconclusive"].append(f.id)
        elif f.classification in REVIEW:
            ev["review"].append(f.id)

    if ev["blocking"]:
        ev["decision"] = "block"
    elif ev["inconclusive"]:
        ev["decision"] = DECISION_ON_INCONCLUSIVE[policy.get("inconclusive_result", "error")]
    elif ev["review"]:
        ev["decision"] = "review_required"
    else:
        ev["decision"] = "safe_under_tested_conditions"
    return ev
