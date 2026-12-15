"""CLI behaviour end to end, on the payment example (reuses its cached venvs)."""
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
import yaml
from typer.testing import CliRunner

from codevow.cli import app

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "payment-api"
cli = CliRunner()


@pytest.fixture(scope="module")
def run_dir(tmp_path_factory):
    out = tmp_path_factory.mktemp("cli-run")
    res = cli.invoke(app, ["run", str(EXAMPLE / "codevow.yaml"), "--out", str(out), "--json", "--quiet"])
    assert res.exit_code == 1, res.output  # policy violation
    summary = json.loads(res.stdout)
    assert summary["recommendation"] == "block"
    return out


def test_version():
    res = cli.invoke(app, ["version"])
    assert res.exit_code == 0 and "codevow" in res.stdout


def test_validate_previews_without_executing():
    res = cli.invoke(app, ["validate", str(EXAMPLE / "codevow.yaml")])
    assert res.exit_code == 0, res.output
    assert "only valid under candidate" in res.stdout and "approved" in res.stdout


def test_validate_rejects_unknown_keys(tmp_path):
    cfg = yaml.safe_load((EXAMPLE / "codevow.yaml").read_text())
    cfg["exectuion"] = {}  # typo
    p = tmp_path / "codevow.yaml"
    p.write_text(yaml.safe_dump(cfg))
    res = cli.invoke(app, ["validate", str(p)])
    assert res.exit_code == 2 and "exectuion" in res.output


def test_init_writes_templates_and_refuses_overwrite(tmp_path):
    assert cli.invoke(app, ["init", str(tmp_path)]).exit_code == 0
    assert (tmp_path / "codevow.yaml").exists() and (tmp_path / "codevow_adapter.py").exists()
    compile((tmp_path / "codevow_adapter.py").read_text(), "adapter", "exec")
    assert cli.invoke(app, ["init", str(tmp_path)]).exit_code == 2


def test_doctor():
    res = cli.invoke(app, ["doctor", str(EXAMPLE / "codevow.yaml")])
    assert res.exit_code == 0, res.output


def test_export_all_formats(run_dir):
    res = cli.invoke(app, ["export", str(run_dir)])
    assert res.exit_code == 0, res.output
    suite = ET.parse(run_dir / "junit.xml").getroot()
    assert int(suite.get("failures")) >= 2
    sarif = json.loads((run_dir / "codevow.sarif").read_text())
    assert sarif["version"] == "2.1.0" and any(r["level"] == "error" for r in sarif["runs"][0]["results"])
    md = (run_dir / "summary.md").read_text(encoding="utf-8")
    assert "Recommendation: block" in md and "```json" in md


def test_report_rerenders(run_dir):
    (run_dir / "report.html").unlink()
    assert cli.invoke(app, ["report", str(run_dir)]).exit_code == 0
    assert (run_dir / "report.html").exists()


def test_replay_same_sdks_persists_everything(run_dir, tmp_path):
    res = cli.invoke(app, ["replay", str(run_dir), "--out", str(tmp_path / "r"), "--json", "--quiet"])
    assert res.exit_code == 1, res.output
    rp = json.loads(res.stdout)["replay"]
    assert rp["persisting"] and not rp["resolved"] and not rp["new"]


def test_replay_after_dropping_broken_version_resolves_its_findings(run_dir, tmp_path):
    cfg = yaml.safe_load((EXAMPLE / "codevow.yaml").read_text())
    cfg["sdk"]["versions"] = [{"version": "2.0.0", "source": str(EXAMPLE / "sdk" / "v2")}]
    for k in ("baseline", "candidate"):
        cfg["contract"][k] = str(EXAMPLE / cfg["contract"][k])
    cfg["adapter"] = str(EXAMPLE / "adapter.py")
    cfg["execution"]["cache_dir"] = str(EXAMPLE / ".codevow" / "envs")
    p = tmp_path / "codevow.yaml"
    p.write_text(yaml.safe_dump(cfg))
    res = cli.invoke(app, ["replay", str(run_dir), "--config", str(p), "--out", str(tmp_path / "r"), "--json", "--quiet"])
    assert res.exit_code == 0, res.output
    out = json.loads(res.stdout)
    assert out["recommendation"] == "safe_under_tested_conditions"
    assert len(out["replay"]["resolved"]) >= 3 and not out["replay"]["new"]


def test_missing_run_dir_results(tmp_path):
    assert cli.invoke(app, ["report", str(tmp_path)]).exit_code == 2


def test_benchmark_suite_passes(tmp_path):
    res = cli.invoke(app, ["benchmark", str(ROOT / "benchmarks" / "manifest.yaml"), "--out", str(tmp_path), "--json"])
    assert res.exit_code == 0, res.output
    totals = json.loads(res.stdout)["totals"]
    assert totals["matched"] == totals["expected"] and totals["unexpected"] == 0


def _example_config(tmp_path, policy):
    cfg = yaml.safe_load((EXAMPLE / "codevow.yaml").read_text())
    for k in ("baseline", "candidate"):
        cfg["contract"][k] = str(EXAMPLE / cfg["contract"][k])
    cfg["adapter"] = str(EXAMPLE / "adapter.py")
    for v in cfg["sdk"]["versions"]:
        v["source"] = str(EXAMPLE / v["source"])
    cfg["execution"]["cache_dir"] = str(EXAMPLE / ".codevow" / "envs")
    cfg["policy"] = policy
    p = tmp_path / "codevow.yaml"
    p.write_text(yaml.safe_dump(cfg))
    return p


def _json_run(args):
    res = cli.invoke(app, args + ["--json", "--quiet"])
    return res.exit_code, json.loads(res.stdout)


def test_policy_exceptions_and_supported_versions(run_dir, tmp_path):
    ids = [f["id"] for f in json.loads((run_dir / "results.json").read_text(encoding="utf-8"))["findings"]
           if f["classification"] == "confirmed_regression"]
    excs = [{"finding": i, "reason": "1.0 sunset", "owner": "alice", "created": "2026-12-01", "expires": "2099-01-01"}
            for i in ids]
    p = _example_config(tmp_path, {"exceptions": excs, "expected_differences": [
        {"sdk_version": "2.0.0", "observation": k, "reason": "strip on purpose"} for k in ("description", "payment_id")]})
    code, out = _json_run(["run", str(p), "--out", str(tmp_path / "a")])
    assert (code, out["recommendation"]) == (0, "safe_under_tested_conditions")
    assert len(out["policy_evaluation"]["exceptions_applied"]) == len(ids)

    # Expired exceptions stop applying: back to block.
    for e in excs:
        e["expires"] = "2026-12-02"
    p = _example_config(tmp_path, {"exceptions": excs})
    code, out = _json_run(["run", str(p), "--out", str(tmp_path / "b")])
    assert code == 1 and len(out["policy_evaluation"]["exceptions_expired"]) == len(ids)
    assert "expired" in (tmp_path / "b" / "report.html").read_text(encoding="utf-8")

    # Only 2.0.0 supported: 1.0.0 regressions do not block.
    p = _example_config(tmp_path, {"supported_versions": ["2.0.0"]})
    code, out = _json_run(["run", str(p), "--out", str(tmp_path / "c")])
    assert (code, out["recommendation"]) == (0, "review_required")


def test_bad_exception_is_a_config_error(tmp_path):
    p = _example_config(tmp_path, {"exceptions": [{"finding": "CV-1", "reason": "x"}]})
    res = cli.invoke(app, ["validate", str(p)])
    assert res.exit_code == 2 and "owner" in res.output


def test_baseline_block_new_only(run_dir, tmp_path):
    p = _example_config(tmp_path, {"block_new_only": True})
    code, out = _json_run(["run", str(p), "--out", str(tmp_path / "pr"), "--baseline", str(run_dir)])
    assert code == 0 and out["recommendation"] == "review_required"
    assert out["baseline_comparison"]["new"] == [] and out["baseline_comparison"]["persisting"]
    assert out["policy_evaluation"]["known_in_baseline"]
    assert cli.invoke(app, ["export", str(tmp_path / "pr"), "-f", "junit"]).exit_code == 0
    assert ET.parse(tmp_path / "pr" / "junit.xml").getroot().get("failures") == "0"


def test_compare_command(run_dir, tmp_path):
    p = _example_config(tmp_path, {})
    cfg = yaml.safe_load(p.read_text())
    cfg["sdk"]["versions"] = cfg["sdk"]["versions"][1:]
    p.write_text(yaml.safe_dump(cfg))
    assert cli.invoke(app, ["run", str(p), "--out", str(tmp_path / "only2"), "--quiet"]).exit_code == 0
    res = cli.invoke(app, ["compare", str(run_dir), str(tmp_path / "only2"), "--fail-on-new"])
    assert res.exit_code == 0 and "resolved" in res.stdout
    res = cli.invoke(app, ["compare", str(tmp_path / "only2"), str(run_dir), "--fail-on-new"])
    assert res.exit_code == 1


def test_explain_with_local_fake_model(run_dir, tmp_path):
    import shutil
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    work = tmp_path / "run"
    shutil.copytree(run_dir, work)
    finding = json.loads((work / "results.json").read_text(encoding="utf-8"))["findings"][0]["id"]
    replies = [json.dumps({"summary": "1.0.0 rejects numeric ids.", "findings": [
        {"id": finding, "likely_cause": "str-only field", "suggested_fix": "accept int", "confidence": "medium"}],
        "suggested_tests": [{"description": "big id", "example_response": {"payment_id": 10**12, "amount": 1, "status": "success"}}]}),
        "not json at all"]

    class H(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            self.rfile.read(int(self.headers["Content-Length"]))
            data = json.dumps({"message": {"content": replies.pop(0)}}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers()
            self.wfile.write(data)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        res = cli.invoke(app, ["explain", str(work), "--base-url", url, "--model", "fake"])
        assert res.exit_code == 0, res.output
        saved = json.loads((work / "results.json").read_text(encoding="utf-8"))
        ai = saved["intelligence"]["ai"]
        assert ai["findings"][0]["id"] == finding and ai["suggested_tests"][0]["valid_under_candidate"] is True
        assert saved["recommendation"] == "block"  # the model never changes the verdict
        assert "AI hypotheses (not verified)" in (work / "report.html").read_text(encoding="utf-8")
        before = (work / "results.json").read_text(encoding="utf-8")
        res = cli.invoke(app, ["explain", str(work), "--base-url", url, "--model", "fake"])
        assert res.exit_code == 3 and (work / "results.json").read_text(encoding="utf-8") == before
    finally:
        srv.shutdown()
