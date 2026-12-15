"""End-to-end on examples/payment-api: real venvs, real pydantic, real SDK decoding.

First run builds two venvs (needs PyPI or a pip cache); later runs reuse them.
"""
import shutil
from pathlib import Path

import pytest
import yaml

from codevow.engine import EXIT_CONFIG, EXIT_INCONCLUSIVE, EXIT_OK, EXIT_POLICY, ConfigError, run
from codevow.regression import run_test

pytestmark = pytest.mark.integration
EXAMPLE = Path(__file__).resolve().parents[2] / "examples" / "payment-api"


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    return run(EXAMPLE / "codevow.yaml", tmp_path_factory.mktemp("run"), log=lambda *a: None)


def variant(tmp_path, **changes):
    cfg = yaml.safe_load((EXAMPLE / "codevow.yaml").read_text())
    for dotted, value in changes.items():
        node = cfg
        *path, last = dotted.split("__")
        for p in path:
            node = node[p]
        node[last] = value
    for k in ("baseline", "candidate"):
        cfg["contract"][k] = str(EXAMPLE / cfg["contract"][k])
    cfg["adapter"] = str(EXAMPLE / "adapter.py")
    cfg["execution"]["cache_dir"] = str(EXAMPLE / ".codevow" / "envs")  # reuse the example's venvs
    for v in cfg["sdk"]["versions"]:
        if v["source"].startswith("./"):
            v["source"] = str(EXAMPLE / v["source"])
    p = tmp_path / "codevow.yaml"
    p.write_text(yaml.safe_dump(cfg))
    return p


def test_detects_int_payment_id_regression_in_old_sdk_only(result):
    res, code = result
    assert code == EXIT_POLICY and res["recommendation"] == "block"
    regs = [f for f in res["findings"] if f["classification"] == "confirmed_regression"]
    assert regs and all(f["sdk_version"] == "1.0.0" and f["cause"] == "contract-change" for f in regs)
    id_reg = next(f for f in regs if f["signature"] == "ValidationError[payment_id:string_type]")
    assert id_reg["reproducible"] is True
    assert isinstance(id_reg["reduced"]["payment_id"], int)
    assert set(id_reg["reduced"]) == {"payment_id", "amount", "status"}  # only required fields left
    assert id_reg["reduced_outcomes"]["1.0.0"]["kind"] == "error"
    assert id_reg["reduced_outcomes"]["2.0.0"]["kind"] == "ok"
    assert any(f["signature"] == "ValidationError[status:literal_error]" for f in regs)


def test_baseline_cases_pass_in_both_versions(result):
    res, _ = result
    for v in ("1.0.0", "2.0.0"):
        both = res["matrix"][v]["both"]
        assert both["error"] == 0 and both["other"] == 0 and both["ok"] > 0


def test_regression_tests_reproduce_and_pass_after_fix(result):
    res, _ = result
    envs = {e["sdk_version"]: e["python"] for e in res["environments"]}
    for f in res["findings"]:
        if f["classification"] == "confirmed_regression":
            assert f["regression_verification"] == {"1.0.0": False, "2.0.0": True}
            assert not run_test(envs["1.0.0"], Path(f["regression_test"]))   # reproduces
            assert run_test(envs["2.0.0"], Path(f["regression_test"]))       # the "fixed" SDK passes


def test_whitespace_stripping_is_a_potential_difference_not_a_regression(result):
    res, _ = result
    diffs = {f["observation_key"] for f in res["findings"] if f["classification"] == "potential_behavioral_difference"}
    assert "description" in diffs


def test_report_written(result):
    res, _ = result
    html = Path(res["artifacts"]["report"]).read_text(encoding="utf-8")
    assert "BLOCK according to policy" in html and "Reduced response" in html


def test_passing_control_single_version_same_contract(tmp_path):
    p = variant(tmp_path, contract__candidate=str(EXAMPLE / "openapi-old.yaml"),
                sdk__versions=[{"version": "1.0.0", "source": "./sdk/v1"}])
    res, code = run(p, tmp_path / "out", log=lambda *a: None)
    assert (code, res["recommendation"], res["findings"]) == (EXIT_OK, "safe_under_tested_conditions", [])


def test_unapproved_source_is_environment_failure(tmp_path):
    p = variant(tmp_path, execution__approved_sources=["pypi"])
    res, code = run(p, tmp_path / "out", log=lambda *a: None)
    assert code == EXIT_INCONCLUSIVE
    assert {f["classification"] for f in res["findings"]} == {"environment_failure"}


def test_install_failure_is_environment_failure_not_regression(tmp_path):
    broken = tmp_path / "broken-sdk"
    shutil.copytree(EXAMPLE / "sdk" / "v1", broken, ignore=shutil.ignore_patterns("build", "*.egg-info"))
    (broken / "pyproject.toml").write_text("this is not toml = = =")
    p = variant(tmp_path, sdk__versions=[{"version": "1.0.0", "source": str(broken)},
                                         {"version": "2.0.0", "source": "./sdk/v2"}])
    res, code = run(p, tmp_path / "out", log=lambda *a: None)
    env = {e["sdk_version"]: e["status"] for e in res["environments"]}
    assert env == {"1.0.0": "install_failed", "2.0.0": "ready"}
    assert not any(f["classification"] == "confirmed_regression" for f in res["findings"])
    assert code == EXIT_INCONCLUSIVE


def test_invalid_config(tmp_path):
    p = variant(tmp_path, execution__max_cases=0)
    with pytest.raises(ConfigError, match="max_cases"):
        run(p, tmp_path / "out", log=lambda *a: None)
    assert EXIT_CONFIG == 2
