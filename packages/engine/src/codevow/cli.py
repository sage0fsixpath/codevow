"""codevow command-line interface.

Exit codes (stable): 0 ok/review, 1 policy violation, 2 invalid configuration, 3 insufficient evidence,
130 cancelled.
"""
from __future__ import annotations

import importlib.metadata
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Annotated, Optional

import typer
from rich.console import Console
from rich.table import Table

from . import __version__
from .engine import EXIT_CONFIG, EXIT_INCONCLUSIVE, EXIT_OK, EXIT_POLICY, ConfigError, load_config, run
from .exports import FORMATS
from .report import render

app = typer.Typer(no_args_is_help=True, add_completion=False, rich_markup_mode=None,
                  help="Codevow: know what breaks before you ship. Docs: README.md and docs/ in the repository.")
err = Console(stderr=True, highlight=False)
out = Console(highlight=False)
EXIT_CANCELLED = 130

Config = Annotated[Path, typer.Argument(help="Path to codevow.yaml", exists=True, dir_okay=False)]
RunDir = Annotated[Path, typer.Argument(help="A run directory containing results.json", exists=True, file_okay=False)]


def _load_results(run_dir: Path) -> dict:
    p = run_dir / "results.json"
    if not p.is_file():
        err.print(f"codevow: {p} not found. Pass the directory a 'codevow run' wrote.")
        raise typer.Exit(EXIT_CONFIG)
    return json.loads(p.read_text(encoding="utf-8"))


def _summary(r: dict) -> None:
    t = Table(title=f"{r['project']}: {r['recommendation'].replace('_', ' ').upper()}", title_justify="left")
    for col in ("Finding", "Classification", "Severity", "SDK", "Signature", "Cases"):
        t.add_column(col, overflow="fold")
    for f in r["findings"]:
        t.add_row(f["id"], f["classification"].replace("_", " "), f["severity"], f["sdk_version"], f["signature"],
                  str(len(f["case_ids"])))
    out.print(t if r["findings"] else f"{r['project']}: no findings under the tested conditions "
                                      f"({r['recommendation'].replace('_', ' ')})")
    causes = ((r.get("intelligence") or {}).get("analysis") or {}).get("root_causes") or []
    if len(causes) > 1 or (causes and len(r["findings"]) > len(causes)):
        out.print("Root causes (cases per SDK version):")
        for rc in causes[:10]:
            out.print(f"  {rc['cause']}  " + ", ".join(f"{v} ({n})" for v, n in rc["versions"].items()))
        if len(causes) > 10:
            out.print(f"  ... {len(causes) - 10} more in the report")


def _execute(config: Path, out_dir: Optional[Path], as_json: bool, quiet: bool, replay_of: dict | None = None,
             baseline: dict | None = None):
    log = (lambda *a: None) if quiet else (lambda *a: err.print(*a))
    try:
        results, code = run(config, out_dir, log=log, replay_of=replay_of, baseline=baseline)
    except ConfigError as e:
        err.print(f"codevow: invalid configuration: {e}")
        raise typer.Exit(EXIT_CONFIG)
    except KeyboardInterrupt:
        err.print("codevow: cancelled; workers stopped, no results written.")
        raise typer.Exit(EXIT_CANCELLED)
    if as_json:
        keys = ("run_id", "recommendation", "summary", "artifacts", "replay", "baseline_comparison", "policy_evaluation")
        out.print_json(json.dumps({k: results[k] for k in keys if k in results} | {"findings": [
            {k: f[k] for k in ("id", "classification", "severity", "sdk_version", "signature", "reproducible",
                               "reduced", "regression_test")} for f in results["findings"]]}))
    else:
        _summary(results)
        out.print(f"report: {results['artifacts']['report']}")
    raise typer.Exit(code)


@app.command("run")
def run_cmd(config: Config,
            out_dir: Annotated[Optional[Path], typer.Option("--out", help="Output dir (default .codevow/runs/<id>)")] = None,
            as_json: Annotated[bool, typer.Option("--json", help="Machine-readable summary on stdout")] = False,
            quiet: Annotated[bool, typer.Option("--quiet", "-q", help="No progress output")] = False,
            baseline: Annotated[Optional[Path], typer.Option(
                help="Run dir from the base branch; enables policy.block_new_only", exists=True, file_okay=False)] = None):
    """Generate cases, execute every SDK version, classify, minimize and report."""
    _execute(config, out_dir, as_json, quiet, baseline=_load_results(baseline) if baseline else None)


@app.command()
def replay(run_dir: RunDir,
           config: Annotated[Optional[Path], typer.Option(help="Config to use (default: the one the run used)")] = None,
           out_dir: Annotated[Optional[Path], typer.Option("--out")] = None,
           as_json: Annotated[bool, typer.Option("--json")] = False,
           quiet: Annotated[bool, typer.Option("--quiet", "-q")] = False):
    """Re-execute a previous run's cases and reduced responses (e.g. after an SDK fix) and compare findings."""
    previous = _load_results(run_dir)
    config = config or Path(previous["config"])
    if not config.is_file():
        err.print(f"codevow: config {config} not found; pass --config")
        raise typer.Exit(EXIT_CONFIG)
    _execute(config, out_dir, as_json, quiet, replay_of=previous)


@app.command()
def compare(old: RunDir, new: RunDir,
            fail_on_new: Annotated[bool, typer.Option(help="Exit 1 if NEW has findings OLD did not")] = False):
    """Compare the findings of two runs (e.g. base branch vs pull request) by stable finding ID."""
    from .policy import compare as compare_findings
    a, b = _load_results(old), _load_results(new)
    diff = compare_findings(a["findings"], [f["id"] for f in b["findings"]])
    by_id = {f["id"]: f for f in a["findings"] + b["findings"]}
    t = Table("Status", "Finding", "Classification", "SDK", "Signature", title=f"{a['run_id']} -> {b['run_id']}",
              title_justify="left")
    for status in ("new", "resolved", "persisting"):
        for fid in diff[status]:
            f = by_id[fid]
            t.add_row(status, fid, f["classification"].replace("_", " "), f["sdk_version"], f["signature"])
    out.print(t)
    out.print(f"{len(diff['new'])} new, {len(diff['resolved'])} resolved, {len(diff['persisting'])} persisting")
    raise typer.Exit(EXIT_POLICY if fail_on_new and diff["new"] else EXIT_OK)


@app.command()
def validate(config: Config):
    """Check the config and contracts and preview generated cases, without executing any SDK."""
    from .contracts import ContractError, load_contract
    from .generate import generate_cases
    try:
        cfg = load_config(config)
        op = cfg["contract"].get("operation")
        contracts = {role: load_contract(cfg["_dir"] / cfg["contract"][role], op) for role in ("baseline", "candidate")}
    except (ConfigError, ContractError) as e:
        err.print(f"codevow: invalid: {e}")
        raise typer.Exit(EXIT_CONFIG)
    if not (cfg["_dir"] / cfg["adapter"]).is_file():
        err.print(f"codevow: invalid: adapter {cfg['adapter']} not found")
        raise typer.Exit(EXIT_CONFIG)
    gen = generate_cases(contracts, cfg["execution"]["seed"], cfg["execution"]["max_cases"])
    for role, c in contracts.items():
        out.print(f"{role}: {c.path} ({c.kind}, sha256 {c.sha256[:12]})")
        for u in c.unsupported:
            out.print(f"  not targeted by generator: {u}")
    diff = sum(c.contract_difference for c in gen.cases)
    out.print(f"cases: {len(gen.cases)} ({diff} only valid under candidate), {gen.invalid_filtered} invalid discarded")
    for v in cfg["sdk"]["versions"]:
        kind = "pypi" if v["source"] == "pypi" else "local"
        ok = kind in cfg["execution"]["approved_sources"]
        out.print(f"sdk {cfg['sdk']['package']}=={v['version']}: {kind} source {'approved' if ok else 'NOT approved'}")
    out.print("valid")


@app.command()
def report(run_dir: RunDir):
    """Re-render report.html from results.json and print the summary."""
    r = _load_results(run_dir)
    (run_dir / "report.html").write_text(render(r), encoding="utf-8")
    _summary(r)
    out.print(f"report: {run_dir / 'report.html'}")


@app.command()
def export(run_dir: RunDir,
           fmt: Annotated[str, typer.Option("--format", "-f", help="junit | markdown | sarif | all")] = "all",
           out_dir: Annotated[Optional[Path], typer.Option("--out", help="Directory (default: the run dir)")] = None):
    """Export a run as JUnit XML, Markdown (PR comments) or SARIF (code scanning)."""
    if fmt != "all" and fmt not in FORMATS:
        err.print(f"codevow: unknown format {fmt!r}; use one of {', '.join(FORMATS)} or all")
        raise typer.Exit(EXIT_CONFIG)
    r = _load_results(run_dir)
    target = out_dir or run_dir
    target.mkdir(parents=True, exist_ok=True)
    for name, (fn, filename) in FORMATS.items():
        if fmt in ("all", name):
            (target / filename).write_text(fn(r), encoding="utf-8")
            out.print(f"{name}: {target / filename}")


CONFIG_TEMPLATE = """\
project: my-api

contract:
  baseline: ./openapi-old.yaml      # the contract your SDKs were written against
  candidate: ./openapi-new.yaml     # the contract you want to release
  operation: {path: /things/{id}, method: get, status: "200"}

adapter: ./codevow_adapter.py

sdk:
  package: my-sdk                   # distribution name, as in `pip install my-sdk`
  versions:
    - {version: "1.0.0", source: pypi}       # installs my-sdk==1.0.0 from PyPI
    - {version: "2.0.0", source: ./path/to/sdk}  # or a local project directory / wheel

execution:
  timeout_seconds: 30
  max_cases: 200
  seed: 42
  repeat_failures: 3
  approved_sources: []   # add "pypi" and/or "local" once you have reviewed the sources above

policy:
  block_confirmed_regressions: true
  expected_differences: []
"""

ADAPTER_TEMPLATE = '''\
"""Codevow adapter: runs inside each SDK version's environment."""
import json


class Adapter:
    def initialize(self, config):
        self.config = config

    def decode_response(self, response):
        """response = {"status": int, "headers": dict, "body": parsed JSON}.
        Push it through the SDK's real decoding path, e.g. with a mock HTTP transport,
        and return the SDK object. Create a fresh client on every call."""
        raise NotImplementedError("call your SDK here")

    def normalize_result(self, result):
        """Turn the SDK object into plain data (dict/list/str/int/...)."""
        return result

    def extract_observations(self, result):
        """Return {name: JSON value} - what Codevow compares between SDK versions."""
        return {"result": result}

    def failure_signature(self, exc):
        """Optional: a stable id for 'the same failure' that does not contain input values."""
        return None
'''


@app.command()
def init(directory: Annotated[Path, typer.Argument(file_okay=False)] = Path("."),
         force: Annotated[bool, typer.Option(help="Overwrite existing files")] = False):
    """Write a starter codevow.yaml and adapter into DIRECTORY."""
    directory.mkdir(parents=True, exist_ok=True)
    files = {directory / "codevow.yaml": CONFIG_TEMPLATE, directory / "codevow_adapter.py": ADAPTER_TEMPLATE}
    existing = [p for p in files if p.exists()]
    if existing and not force:
        err.print(f"codevow: {', '.join(map(str, existing))} already exist; use --force to overwrite")
        raise typer.Exit(EXIT_CONFIG)
    for p, text in files.items():
        p.write_text(text, encoding="utf-8")
        out.print(f"wrote {p}")
    out.print("next: edit both files, then `codevow validate codevow.yaml` and `codevow run codevow.yaml`")


@app.command()
def doctor(config: Annotated[Optional[Path], typer.Argument(help="Optional codevow.yaml to check")] = None):
    """Check that this machine can run Codevow."""
    checks: list[tuple[str, bool, str]] = []
    checks.append(("python >= 3.11", sys.version_info >= (3, 11), sys.version.split()[0]))
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
        p = subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(Path(d) / "v")],
                           capture_output=True, text=True)
        checks.append(("venv module", p.returncode == 0, p.stderr.strip()[-200:] or "ok"))
    p = subprocess.run([sys.executable, "-m", "pip", "--version"], capture_output=True, text=True)
    checks.append(("pip", p.returncode == 0, p.stdout.split(" from ")[0] or p.stderr[-200:]))
    for dist in ("jsonschema", "pyyaml", "typer"):
        try:
            checks.append((dist, True, importlib.metadata.version(dist)))
        except importlib.metadata.PackageNotFoundError:
            checks.append((dist, False, "not installed"))
    checks.append(("disk free >= 1 GiB", shutil.disk_usage(".").free > 2**30,
                   f"{shutil.disk_usage('.').free // 2**20} MiB"))
    if config:
        try:
            load_config(config)
            checks.append(("config", True, str(config)))
        except ConfigError as e:
            checks.append(("config", False, str(e)))
    t = Table("Check", "Result", "Detail")
    for name, ok, detail in checks:
        t.add_row(name, "ok" if ok else "FAIL", detail)
    out.print(t)
    raise typer.Exit(EXIT_OK if all(ok for _, ok, _ in checks) else EXIT_CONFIG)


@app.command()
def benchmark(manifest: Annotated[Path, typer.Argument(exists=True, dir_okay=False)] = Path("benchmarks/manifest.yaml"),
              out_dir: Annotated[Optional[Path], typer.Option("--out")] = None,
              as_json: Annotated[bool, typer.Option("--json")] = False):
    """Run the seeded-defect benchmark suite and score detection."""
    from .benchmark import run_benchmark
    result = run_benchmark(manifest, out_dir, log=lambda *a: err.print(*a))
    if as_json:
        out.print_json(json.dumps(result))
    else:
        t = Table(title="Codevow benchmark", title_justify="left")
        for col in ("Scenario", "Expected", "Matched", "Missed", "Unexpected", "Recommendation", "Seconds", "Reducer bytes"):
            t.add_column(col, overflow="fold")
        for s in result["scenarios"]:
            t.add_row(s["name"], str(s["expected"]), str(s["matched"]), str(len(s["missed"])), str(len(s["unexpected"])),
                      s["recommendation"] + ("" if s["recommendation_ok"] else " (MISMATCH)"),
                      f"{s['seconds']:.1f}", str(s["max_reduced_bytes"] or "-"))
        out.print(t)
        tot = result["totals"]
        out.print(f"detected {tot['matched']}/{tot['expected']} expected findings, {tot['unexpected']} unexpected findings, "
                  f"{tot['recommendation_mismatches']} recommendation mismatches, {tot['seconds']:.1f}s")
    raise typer.Exit(EXIT_OK if result["passed"] else EXIT_POLICY)


@app.command()
def upload(run_dir: RunDir,
           server: Annotated[str, typer.Option(envvar="CODEVOW_SERVER", help="e.g. https://codevow.example.com")],
           project: Annotated[str, typer.Option(help="Project slug on the server")],
           release: Annotated[Optional[str], typer.Option(help="Release label, e.g. v2.4.0")] = None,
           commit: Annotated[Optional[str], typer.Option(help="Git commit SHA")] = None,
           include_all_cases: Annotated[bool, typer.Option(
               help="Also send cases no finding refers to (default: only evidence for findings)")] = False):
    """Upload a run to a Codevow server. The runner token is read from CODEVOW_TOKEN (never a flag)."""
    import os
    from .upload import UploadError, build_payload
    from .upload import upload as do_upload
    token = os.environ.get("CODEVOW_TOKEN", "")
    if not token.startswith("cvr_"):
        err.print("codevow: set CODEVOW_TOKEN to a runner token (cvr_...) created in the web app under Runners")
        raise typer.Exit(EXIT_CONFIG)
    payload = build_payload(_load_results(run_dir), project, release, commit, include_all_cases)
    try:
        res = do_upload(server, token, payload)
    except UploadError as e:
        err.print(f"codevow: upload failed: {e}")
        raise typer.Exit(EXIT_INCONCLUSIVE)
    out.print(f"{'already uploaded' if res.get('duplicate') else 'uploaded'}: run {res['id']}")


@app.command()
def explain(run_dir: RunDir,
            provider: Annotated[str, typer.Option(envvar="CODEVOW_LLM_PROVIDER", help="ollama | openai (any OpenAI-compatible server, e.g. llama.cpp)")] = "ollama",
            model: Annotated[str, typer.Option(envvar="CODEVOW_LLM_MODEL", help="Model name on that server")] = "llama3.1",
            base_url: Annotated[Optional[str], typer.Option(envvar="CODEVOW_LLM_BASE_URL", help="Default: http://localhost:11434 (ollama) or http://localhost:8080 (openai)")] = None,
            audience: Annotated[str, typer.Option(help="engineer | manager")] = "engineer",
            allow_remote: Annotated[bool, typer.Option(help="Allow a non-local model server. Evidence about your API leaves this machine.")] = False,
            dry_run: Annotated[bool, typer.Option(help="Print exactly what would be sent, send nothing")] = False):
    """Optional: ask a language model for hypotheses about a run's findings. Never changes a verdict."""
    from . import llm
    r = _load_results(run_dir)
    if audience not in llm.AUDIENCE:
        err.print("codevow: --audience must be engineer or manager")
        raise typer.Exit(EXIT_CONFIG)
    if dry_run:
        out.print_json(json.dumps(llm.messages(llm.build_evidence(r), audience)))
        return
    base_url = base_url or ("http://localhost:11434" if provider == "ollama" else "http://localhost:8080")
    validator = None
    try:
        from .contracts import load_contract
        cfg = load_config(r["config"])
        validator = load_contract(cfg["_dir"] / cfg["contract"]["candidate"], cfg["contract"].get("operation")).validator()
    except Exception:  # noqa: BLE001 - checking suggestions is best effort; they are then marked unchecked
        pass
    try:
        ai = llm.explain(r, provider, base_url, model, allow_remote=allow_remote, audience=audience,
                         candidate_validator=validator)
    except llm.LLMError as e:
        err.print(f"codevow: explain failed: {e}")
        raise typer.Exit(EXIT_INCONCLUSIVE)
    r.setdefault("intelligence", {})["ai"] = ai
    (run_dir / "results.json").write_text(json.dumps(r, indent=2, ensure_ascii=False), encoding="utf-8")
    (run_dir / "report.html").write_text(render(r), encoding="utf-8")
    out.print(ai["label"])
    out.print(f"\n{ai['summary']}\n")
    for x in ai["findings"]:
        out.print(f"{x['id']} ({x['confidence']}): {x['likely_cause']}\n  fix: {x['suggested_fix']}")
    for t in ai["suggested_tests"]:
        ok = {True: "valid under candidate contract", False: "NOT valid under candidate contract",
              None: "not checked"}[t["valid_under_candidate"]]
        out.print(f"suggested test ({ok}): {t['description']}")
    if ai["dropped_items"]:
        out.print(f"{ai['dropped_items']} item(s) referring to unknown findings were discarded.")
    out.print(f"saved to {run_dir / 'results.json'} and report.html")


exceptions_app = typer.Typer(no_args_is_help=True, help="Policy exceptions approved in the Codevow web app.")
app.add_typer(exceptions_app, name="exceptions")


@exceptions_app.command("pull")
def exceptions_pull(server: Annotated[str, typer.Option(envvar="CODEVOW_SERVER")],
                    project: Annotated[str, typer.Option(help="Project slug on the server")],
                    out_file: Annotated[Path, typer.Option("--out", help="File to write")] = Path("codevow-exceptions.yaml")):
    """Write approved exceptions to a file. Point policy.exceptions_file at it in codevow.yaml."""
    import os
    import yaml
    from .upload import UploadError, pull_exceptions
    token = os.environ.get("CODEVOW_TOKEN", "")
    if not token.startswith("cvr_"):
        err.print("codevow: set CODEVOW_TOKEN to a runner token (cvr_...)")
        raise typer.Exit(EXIT_CONFIG)
    try:
        data = pull_exceptions(server, token, project)
    except UploadError as e:
        err.print(f"codevow: could not fetch exceptions: {e}")
        raise typer.Exit(EXIT_INCONCLUSIVE)
    out_file.write_text("# Written by `codevow exceptions pull`; edit exceptions in the web app, not here.\n"
                        + yaml.safe_dump({"exceptions": data["exceptions"]}, sort_keys=False), encoding="utf-8")
    out.print(f"{len(data['exceptions'])} approved exception(s) for {data['project']} -> {out_file}")


@app.command()
def version():
    """Print the Codevow version."""
    out.print(f"codevow {__version__}")


def main() -> int:
    try:
        app()
    except KeyboardInterrupt:
        err.print("codevow: cancelled")
        return EXIT_CANCELLED
    return 0

