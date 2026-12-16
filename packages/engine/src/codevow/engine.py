"""One compatibility run: config → contracts → cases → environments → execution → findings → report."""
from __future__ import annotations

import json
import os
import time
from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path

import yaml

from . import __version__
from .contracts import ContractError, load_contract
from .analysis import analyze
from .diff import Finding, classify, observation_diff
from . import policy as release_policy
from .environments import WORKER_FILE_NAME, prepare, prepare_npm, runner_for
from .execution import Worker, WorkerError
from .generate import canonical, fixed_cases, generate_cases
from .minimize import minimize
from .regression import run_test, write_test
from .redact import redact_messages
from .report import render

EXIT_OK, EXIT_POLICY, EXIT_CONFIG, EXIT_INCONCLUSIVE = 0, 1, 2, 3

LIMITATIONS = [
    "A clean run means no incompatibility was observed for the generated cases; it is not a guarantee.",
    "Cases are generated from the response schema only; request serialization is not tested yet.",
    "Constraints listed under 'Not targeted by generator' are validated, but no values are crafted for them.",
    "SDK code runs in a separate interpreter with a minimal environment and a best-effort socket guard. "
    "That is dependency isolation, not a security sandbox.",
    "Reduced responses are the smallest found within the reduction budget, not proven minimal.",
]


TOP_KEYS = {"project", "contract", "adapter", "adapter_config", "sdk", "execution", "comparison", "policy", "redaction"}
EXEC_KEYS = {"timeout_seconds", "max_cases", "seed", "repeat_failures", "reduction_budget", "max_reductions", "approved_sources",
             "cache_dir", "python"}


class ConfigError(ValueError):
    pass


def load_config(path: str | Path) -> dict:
    path = Path(path).resolve()
    try:
        cfg = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as e:
        raise ConfigError(f"cannot read {path}: {e}") from None
    if not isinstance(cfg, dict):
        raise ConfigError(f"{path}: expected a mapping")

    def need(d, key, where):
        if not isinstance(d, dict) or key not in d or d[key] in (None, ""):
            raise ConfigError(f"{path}: missing required key {where}{key}")
        return d[key]

    unknown = set(cfg) - TOP_KEYS
    if unknown:
        raise ConfigError(f"{path}: unknown top-level key(s) {sorted(unknown)}; allowed: {sorted(TOP_KEYS)}")
    need(cfg, "project", "")
    contract, sdk = need(cfg, "contract", ""), need(cfg, "sdk", "")
    need(contract, "baseline", "contract."), need(contract, "candidate", "contract.")
    need(cfg, "adapter", ""), need(sdk, "package", "sdk.")
    versions = need(sdk, "versions", "sdk.")
    if not isinstance(versions, list) or not versions:
        raise ConfigError(f"{path}: sdk.versions must be a non-empty list")
    for i, v in enumerate(versions):
        if not isinstance(v, dict) or "version" not in v or "source" not in v:
            raise ConfigError(f"{path}: sdk.versions[{i}] needs 'version' and 'source'")
        v["version"] = str(v["version"])
    if len({v["version"] for v in versions}) != len(versions):
        raise ConfigError(f"{path}: duplicate SDK versions")

    ex = cfg.get("execution") or {}
    cfg["execution"] = ex
    if set(ex) - EXEC_KEYS:
        raise ConfigError(f"{path}: unknown execution key(s) {sorted(set(ex) - EXEC_KEYS)}; allowed: {sorted(EXEC_KEYS)}")
    for key, default, lo, hi in (("timeout_seconds", 30, 1, 3600), ("max_cases", 200, 1, 10_000),
                                 ("seed", 0, -(2**63), 2**63), ("repeat_failures", 3, 1, 20),
                                 ("reduction_budget", 300, 0, 10_000), ("max_reductions", 20, 0, 10_000)):
        val = ex.setdefault(key, default)
        if not isinstance(val, int) or isinstance(val, bool) or not lo <= val <= hi:
            raise ConfigError(f"{path}: execution.{key} must be an integer in [{lo}, {hi}]")
    approved = ex.setdefault("approved_sources", [])
    if not isinstance(approved, list) or set(approved) - {"local", "pypi", "npm"}:
        raise ConfigError(f"{path}: execution.approved_sources may contain only 'local', 'pypi' and 'npm'")
    language = sdk.setdefault("language", "python")
    if language not in ("python", "javascript"):
        raise ConfigError(f"{path}: sdk.language must be 'python' or 'javascript' (TypeScript SDKs: their built JavaScript)")
    for i, v in enumerate(versions):
        allowed = ("npm",) if language == "javascript" else ("pypi",)
        if not (v["source"] in allowed or not str(v["source"]).isalpha()):
            raise ConfigError(f"{path}: sdk.versions[{i}].source must be {allowed[0]} or a local path for a {language} SDK")
    cfg["comparison"] = cfg.get("comparison") or {}
    cfg["policy"] = cfg.get("policy") or {}
    if cfg["policy"].get("exceptions_file"):  # e.g. written by `codevow exceptions pull`
        ef = path.parent / cfg["policy"]["exceptions_file"]
        try:
            extra = yaml.safe_load(ef.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError) as e:
            raise ConfigError(f"{path}: cannot read policy.exceptions_file {ef}: {e}") from None
        items = extra.get("exceptions") if isinstance(extra, dict) else extra
        if not isinstance(items, list):
            raise ConfigError(f"{ef}: expected a list of exceptions (or a mapping with an 'exceptions' list)")
        cfg["policy"]["exceptions"] = list(cfg["policy"].get("exceptions") or []) + items
    try:
        release_policy.validate(cfg["policy"])
    except ValueError as e:
        raise ConfigError(f"{path}: {e}") from None
    cfg["_path"], cfg["_dir"] = str(path), path.parent
    return cfg


def _response(status: str, body) -> dict:
    # raw_body is the exact JSON text: SDKs that parse it themselves (e.g. JavaScript with large integers)
    # must see what a real HTTP response would contain, not a value already parsed by the worker.
    return {"status": int(status), "headers": {"content-type": "application/json"}, "body": body,
            "raw_body": json.dumps(body, ensure_ascii=False)}


def run(config_path: str | Path, out_dir: str | Path | None = None, log=print,
        replay_of: dict | None = None, baseline: dict | None = None,
        today: date | None = None) -> tuple[dict, int]:
    """replay_of: a previous results.json. Its cases and reduced responses are re-executed instead of
    generating new ones, and findings are compared to the previous run (resolved / persisting / new).
    baseline: a results.json from the base branch; with policy.block_new_only, regressions it already
    had do not block. today: date used for exception expiry (tests)."""
    cfg = load_config(config_path)
    base = cfg["_dir"]
    ex, comparison, policy = cfg["execution"], cfg["comparison"], cfg["policy"]
    op = cfg["contract"].get("operation")
    status = str((op or {}).get("status", "200"))
    op_label = f"{op['method'].upper()} {op['path']} {status}" if op else "json-schema"
    package = cfg["sdk"]["package"]
    versions = [v["version"] for v in cfg["sdk"]["versions"]]
    adapter = str((base / cfg["adapter"]).resolve())
    if not Path(adapter).is_file():
        raise ConfigError(f"adapter {adapter} does not exist")

    started = datetime.now(timezone.utc)
    run_id = started.strftime("%Y%m%dT%H%M%SZ") + f"-s{ex['seed']}"
    out = Path(out_dir) if out_dir else base / ".codevow" / "runs" / run_id
    out.mkdir(parents=True, exist_ok=True)

    log(f"codevow {__version__} | {cfg['project']} | {op_label}")
    try:
        contracts = {role: load_contract(base / cfg["contract"][role], op) for role in ("baseline", "candidate")}
    except ContractError as e:
        raise ConfigError(str(e)) from None
    for role, c in contracts.items():
        log(f"  {role}: {c.kind}, {len(c.unsupported)} construct(s) not targeted by generator")

    if replay_of is None:
        gen = generate_cases(contracts, ex["seed"], ex["max_cases"])
    else:
        bodies = [c["body"] for c in replay_of["cases"].values()]
        bodies += [f["reduced"] for f in replay_of["findings"] if f.get("reduced") is not None]
        gen = fixed_cases(contracts, bodies)
        log(f"  replaying {len(gen.cases)} stored cases from run {replay_of['run_id']}")
    diff_cases = sum(c.contract_difference for c in gen.cases)
    log(f"  generated {len(gen.cases)} schema-valid cases ({diff_cases} only valid under candidate), "
        f"{gen.invalid_filtered} invalid values discarded")

    envs, workers = [], {}
    for v in cfg["sdk"]["versions"]:
        cache_dir = (base / (ex.get("cache_dir") or os.environ.get("CODEVOW_CACHE_DIR") or ".codevow/envs")).resolve()
        if cfg["sdk"]["language"] == "javascript":
            env = prepare_npm(package, v["version"], str(v["source"]), config_dir=base, cache_dir=cache_dir,
                              approved=ex["approved_sources"], log=log)
        else:
            env = prepare(package, v["version"], str(v["source"]), config_dir=base, cache_dir=cache_dir,
                          approved=ex["approved_sources"], base_python=ex.get("python"), log=log)
        if env.status == "ready":
            command = [*env.runner, str(Path(env.path) / WORKER_FILE_NAME)] if env.language == "javascript" else None
            w = Worker(env.python, adapter, package, cfg.get("adapter_config"), timeout=ex["timeout_seconds"],
                       command=command)
            try:
                ready = w.start()
                if ready["package_version"] != env.sdk_version:
                    env.status = "version_mismatch"
                    env.error = f"configured {env.sdk_version}, installed {ready['package_version']}"
                    w.close()
                else:
                    workers[env.sdk_version] = w
            except WorkerError as e:
                env.status, env.error = "adapter_failed", str(e)
        log(f"  {package}=={env.sdk_version}: {env.status}{' (cached)' if env.cached else ''}")
        envs.append(env)
    env_status = {e.sdk_version: e.status for e in envs}

    try:
        t0 = time.perf_counter()
        outcomes = {v: {c.id: w.run(_response(status, c.body)) for c in gen.cases} for v, w in workers.items()}
        log(f"  executed {sum(map(len, outcomes.values()))} cases in {time.perf_counter() - t0:.1f}s")

        findings = classify(op_label, versions, env_status, gen.cases, outcomes, comparison, policy)
        by_id = {c.id: c for c in gen.cases}
        validators = {role: c.validator() for role, c in contracts.items()}
        ref_version = next((v for v in versions if v in workers), None)
        tol, ignore = comparison.get("float_tolerance", 0) or 0, comparison.get("ignore_paths") or []

        # Reduction and regression tests cost the most: spend them on the most severe, widest findings first.
        weight = {"high": 3, "medium": 2, "low": 1, "info": 0}
        to_reduce = {f.id for f in sorted(findings, key=lambda f: (-weight.get(f.severity, 0), -len(f.case_ids), f.id))
                     [:ex["max_reductions"]]}
        for f in findings:
            if f.classification in ("environment_failure", "inconclusive"):
                f.explanation = _explain(f, package, outcomes, by_id)
                continue
            case = by_id[f.representative]
            w = workers[f.sdk_version]
            if f.observation_key:
                ref_w = workers[ref_version]

                def fails(body, f=f, w=w, ref_w=ref_w, fresh=False):
                    a, b = ref_w.run(_response(status, body), fresh), w.run(_response(status, body), fresh)
                    return (a["kind"] == b["kind"] == "ok"
                            and f.observation_key in observation_diff(a["observations"], b["observations"], tol, ignore))
                f.repeat_signatures = [f.signature if fails(case.body, fresh=True) else "no-difference"
                                       for _ in range(ex["repeat_failures"])]
            else:
                def fails(body, f=f, w=w, fresh=False):
                    r = w.run(_response(status, body), fresh)
                    return r["kind"] == "error" and r["error"]["signature"] == f.signature
                f.repeat_signatures = [(r["error"]["signature"] if r["kind"] != "ok" else "ok")
                                       for r in (w.run(_response(status, case.body), fresh=True)
                                                 for _ in range(ex["repeat_failures"]))]
            f.reproducible = all(s == f.signature for s in f.repeat_signatures)
            if not f.reproducible and f.classification != "intentional_change":
                f.classification, f.severity = "flaky", "medium"

            role = "candidate" if case.valid_under.get("candidate") else "baseline"
            if f.reproducible and f.id not in to_reduce:
                f.reduction = {"skipped": f"over execution.max_reductions ({ex['max_reductions']})"}
            elif f.reproducible:
                red = minimize(case.body, fails, validators[role].is_valid, budget=ex["reduction_budget"])
                f.reduced = red.reduced
                f.reduction = {"steps": red.steps, "executions": red.executions,
                               "budget_exhausted": red.budget_exhausted, "valid_under": role}
                f.reduced_outcomes = {v: w2.run(_response(status, f.reduced)) for v, w2 in workers.items()}
                _regression(f, out, package, adapter, cfg, run_id, ex["seed"], workers, envs, ref_version, ignore)
            f.explanation = _explain(f, package, outcomes, by_id)
    finally:
        for w in workers.values():
            w.close()

    baseline_ids = {f["id"] for f in baseline["findings"]} if baseline is not None else None
    evaluation = release_policy.evaluate(findings, policy, today or datetime.now(timezone.utc).date(), baseline_ids)
    rec = evaluation["decision"]
    results = _results(cfg, run_id, started, op_label, package, contracts, gen, envs, outcomes, findings, rec, workers)
    results["policy_evaluation"] = evaluation
    results["intelligence"] = {"analysis": analyze(contracts, gen.cases, results["findings"],
                                                   {c.id: c.body for c in gen.cases})}
    for f in evaluation["exceptions_expired"]:
        log(f"  WARNING: exception for {f['finding']} (owner {f['owner']}) expired {f['expired']}; it no longer applies")
    if baseline is not None:
        results["baseline_comparison"] = {"of": baseline["run_id"],
                                          **release_policy.compare(baseline["findings"], [f.id for f in findings])}
    if replay_of is not None:
        results["replay"] = {"of": replay_of["run_id"],
                             **release_policy.compare(replay_of["findings"], [f.id for f in findings])}
        log(f"  replay vs {replay_of['run_id']}: {len(results['replay']['resolved'])} resolved, "
            f"{len(results['replay']['persisting'])} persisting, {len(results['replay']['new'])} new")
    if cfg.get("redaction", True):
        redact_messages(results)
    (out / "results.json").write_text(json.dumps(results, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    (out / "report.html").write_text(render(results), encoding="utf-8")
    results["artifacts"] = {"dir": str(out), "report": str(out / "report.html"), "results": str(out / "results.json")}
    log(f"  recommendation: {rec}  |  report: {out / 'report.html'}")
    code = {"block": EXIT_POLICY, "insufficient_evidence": EXIT_INCONCLUSIVE}.get(rec, EXIT_OK)
    return results, code


def _regression(f: Finding, out, package, adapter, cfg, run_id, seed, workers, envs, ref_version, ignore):
    ro = f.reduced_outcomes
    if f.observation_key:
        expected = ro[ref_version].get("observations")
        failing = [f.sdk_version]
    else:
        expected = next((ro[v]["observations"] for v in ro if ro[v]["kind"] == "ok"), None)
        failing = [v for v in ro if ro[v]["kind"] != "ok"]
    passing = [v for v in ro if v not in failing]
    tests = out / "regressions"
    tests.mkdir(exist_ok=True)
    path = write_test(tests / f"test_{f.id.replace('-', '_').lower()}.py", finding=f, package=package,
                      adapter=adapter, config=cfg.get("adapter_config") or {}, response=_response(
                          str(cfg["contract"].get("operation", {}).get("status", "200")), f.reduced),
                      expected=expected, ignore=ignore, failing=failing, passing=passing,
                      run_id=run_id, seed=seed, version=__version__, language=cfg["sdk"]["language"],
                      sdk_dir=next((e.path for e in envs if e.sdk_version in failing), envs[0].path))
    f.regression_test = str(path)
    ready = {e.sdk_version: e for e in envs if e.sdk_version in workers}
    f.regression_verification = {v: run_test(runner_for(e), path, sdk_dir=e.path) for v, e in ready.items()}
    f.regression_reproduces = f.regression_verification == {v: v in passing for v in ready}


def _explain(f: Finding, package, outcomes, by_id) -> str:
    n = len(f.case_ids)
    sdk = f"{package}=={f.sdk_version}"
    if f.classification == "environment_failure":
        return f"{sdk} could not be prepared ({f.signature}). No compatibility conclusion is drawn for it."
    if f.classification == "inconclusive":
        return f"{sdk} produced no result for {n} case(s) ({f.cause}). These cases are not counted as passed or failed."
    others = sorted({v for v, res in outcomes.items() if v != f.sdk_version
                     and all(res.get(c, {}).get("kind") == "ok" for c in f.case_ids)})
    tail = f" The same responses decode in {', '.join(others)}." if others else ""
    red = f" Smallest reproducer found: {canonical(f.reduced)}." if f.reduced is not None else ""
    if f.observation_key:
        return (f"{sdk} returns a different value for '{f.observation_key}' than {f.cause.split()[-1]} on {n} "
                f"case(s) where both versions succeed. Whether this is a bug depends on intended behaviour.{red}")
    if f.classification == "flaky":
        return f"{sdk} failed with {f.signature} once but repeats gave {f.repeat_signatures}. Not reproducible."
    if f.cause == "contract-change":
        what = "responses that the candidate contract allows but the baseline contract did not"
    elif f.cause == "sdk-change":
        what = "responses the baseline contract already allowed and an earlier SDK version handled"
    else:
        what = "responses the baseline contract already allowed (failure predates this change)"
    pre = f"Marked as expected: {f.exception_reason}. " if f.exception_reason else ""
    return f"{pre}{sdk} fails with {f.signature} on {n} {what}.{tail}{red}"


def _results(cfg, run_id, started, op_label, package, contracts, gen, envs, outcomes, findings, rec, workers):
    matrix = {}
    for v, res in outcomes.items():
        cells = {}
        for c in gen.cases:
            g = ("both" if all(c.valid_under.values()) else
                 "candidate_only" if c.valid_under.get("candidate") else "baseline_only")
            cell = cells.setdefault(g, {"ok": 0, "error": 0, "other": 0})
            k = res[c.id]["kind"]
            cell[k if k in ("ok", "error") else "other"] += 1
        matrix[v] = cells
    by_cls: dict[str, int] = {}
    for f in findings:
        by_cls[f.classification] = by_cls.get(f.classification, 0) + 1
    cfg_path = cfg["_path"]
    reproduce = [f"python -m codevow run {cfg_path}   # seed {cfg['execution']['seed']}, deterministic case set"]
    reproduce += [f"{next(e.python for e in envs if e.sdk_version == v)} -I {f.regression_test}   # {f.id} on {v}"
                  for f in findings if f.regression_test for v in f.regression_verification]
    return {
        "codevow_version": __version__, "project": cfg["project"], "run_id": run_id, "config": cfg_path,
        "started_at": started.isoformat(timespec="seconds"), "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "seed": cfg["execution"]["seed"], "operation": op_label, "package": package,
        "recommendation": rec,
        "summary": {"cases": len(gen.cases), "executions": sum(w.executions for w in workers.values()),
                    "invalid_filtered": gen.invalid_filtered, "by_classification": by_cls},
        "contracts": {role: {"path": c.path, "kind": c.kind, "sha256": c.sha256, "unsupported": c.unsupported,
                             "notes": c.notes}
                      for role, c in contracts.items()},
        "coverage": gen.coverage,
        "environments": [asdict(e) for e in envs],
        "matrix": matrix,
        "findings": [asdict(f) for f in findings],
        "cases": {c.id: {"body": c.body, "origin": c.origin, "valid_under": c.valid_under, "tags": c.tags,
                         "outcomes": {v: res[c.id] for v, res in outcomes.items()}} for c in gen.cases},
        "reproduce": "\n".join(reproduce),
        "limitations": LIMITATIONS,
    }
