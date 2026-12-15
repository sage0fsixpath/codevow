"""Seeded-defect benchmark: run each scenario and score findings against what the manifest expects."""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .engine import run
from .generate import canonical


def _match(exp: dict, f: dict) -> bool:
    return (f["sdk_version"] == str(exp["sdk_version"]) and f["classification"] == exp["classification"]
            and exp.get("signature_contains", "") in f["signature"]
            and (not exp.get("observation") or f["observation_key"] == exp["observation"]))


def run_benchmark(manifest: Path, out_dir: Path | None = None, log=print) -> dict:
    manifest = Path(manifest).resolve()
    spec = yaml.safe_load(manifest.read_text(encoding="utf-8"))
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out_dir = Path(out_dir) if out_dir else manifest.parent / ".codevow" / "benchmark" / stamp
    scenarios = []
    for s in spec["scenarios"]:
        log(f"  {s['name']} ...")
        t0 = time.perf_counter()
        results, _code = run(manifest.parent / s["config"], out_dir / s["name"], log=lambda *a: None)
        seconds = time.perf_counter() - t0
        findings, used, missed = results["findings"], set(), []
        for exp in s.get("expect") or []:
            hit = next((i for i, f in enumerate(findings) if i not in used and _match(exp, f)), None)
            if hit is None:
                missed.append(exp)
            else:
                used.add(hit)
        reduced = [len(canonical(f["reduced"])) for f in findings if f.get("reduced") is not None]
        scenarios.append({
            "name": s["name"], "expected": len(s.get("expect") or []), "matched": len(used), "missed": missed,
            "unexpected": [f"{f['id']} {f['classification']} {f['sdk_version']} {f['signature']}"
                           for i, f in enumerate(findings) if i not in used],
            "recommendation": results["recommendation"],
            "recommendation_ok": results["recommendation"] == s["recommendation"],
            "seconds": round(seconds, 3), "executions": results["summary"]["executions"],
            "cases": results["summary"]["cases"], "max_reduced_bytes": max(reduced) if reduced else None,
            "regression_tests_verified": all(f["regression_reproduces"] for f in findings if f.get("regression_test")),
            "run_dir": str(out_dir / s["name"]),
        })
    totals = {"expected": sum(s["expected"] for s in scenarios), "matched": sum(s["matched"] for s in scenarios),
              "unexpected": sum(len(s["unexpected"]) for s in scenarios),
              "recommendation_mismatches": sum(not s["recommendation_ok"] for s in scenarios),
              "seconds": round(sum(s["seconds"] for s in scenarios), 3)}
    passed = all(not s["missed"] and not s["unexpected"] and s["recommendation_ok"] and s["regression_tests_verified"]
                 for s in scenarios)
    result = {"manifest": str(manifest), "started_at": stamp, "passed": passed, "totals": totals, "scenarios": scenarios}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "benchmark.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result
