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
