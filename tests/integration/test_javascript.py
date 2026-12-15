"""JavaScript SDK support: npm environments, the Node worker, JS regression tests.

Needs Node.js 20+ and npm (and the npm registry, or its cache, for zod the first time).
"""
import json
import os
import shutil
from pathlib import Path

import pytest
import yaml

from codevow.engine import ConfigError, load_config, run
from codevow.environments import WORKER_FILE_NAME
from codevow.execution import Worker
from codevow.regression import run_test

pytestmark = [pytest.mark.integration,
              pytest.mark.skipif(not (shutil.which("node") and shutil.which("npm")), reason="needs Node.js and npm")]
ROOT = Path(__file__).resolve().parents[2]
EXAMPLE = ROOT / "examples" / "js-payment-api"


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    return run(EXAMPLE / "codevow.yaml", tmp_path_factory.mktemp("js"), log=lambda *a: None)


def test_same_regressions_as_python_sdk(result):
    res, code = result
    assert code == 1 and res["recommendation"] == "block"
    sigs = {(f["sdk_version"], f["signature"]) for f in res["findings"] if f["classification"] == "confirmed_regression"}
    assert ("1.0.0", "ZodError[payment_id:invalid_type]") in sigs
    assert ("1.0.0", "ZodError[status:invalid_value]") in sigs
    env = res["environments"][0]
    assert env["language"] == "javascript" and env["runtime"].startswith("Node v")
    assert any(x.startswith("zod@") for x in env["freeze"])


def test_large_integer_ids_break_the_fixed_sdk(result):
    """Found by Codevow, not planted: zod 4 rejects integers outside the safe range, the contract allows them."""
    res, _ = result
    f = next(f for f in res["findings"] if f["sdk_version"] == "2.0.0")
    assert f["signature"] == "ZodError[payment_id:too_big]" and f["cause"] == "contract-change"
    assert f["reduced"]["payment_id"] > 2**53


def test_js_regression_tests_reproduce(result):
    res, _ = result
    envs = {e["sdk_version"]: e for e in res["environments"]}
    for f in res["findings"]:
        assert f["regression_test"].endswith(".mjs") and f["regression_reproduces"] is True
        failing = [v for v, ok in f["regression_verification"].items() if not ok]
        for v, e in envs.items():
            assert run_test(["node"], Path(f["regression_test"]), sdk_dir=e["path"]) is (v not in failing)


def _worker(res, tmp_path, body):
    adapter = tmp_path / "adapter.mjs"
    adapter.write_text("export class Adapter {\n  async initialize(c, sdk) { this.sdk = sdk; }\n"
                       f"  async decodeResponse(r) {{ {body} }}\n"
                       "  async normalizeResult(x) { return x; }\n  async extractObservations(x) { return { x }; }\n}\n")
    env = res["environments"][0]
    w = Worker(env["python"], str(adapter), "example-payment-sdk-js", timeout=5,
               command=["node", str(Path(env["path"]) / WORKER_FILE_NAME)])
    w.start()
    return w


def test_node_worker_isolation(result, tmp_path, monkeypatch):
    res, _ = result
    monkeypatch.setenv("CODEVOW_TEST_SECRET", "s3cr3t")
    w = _worker(res, tmp_path, 'console.log("noise"); if (r.body === "net") await fetch("https://example.com"); '
                               'if (r.body === "env") return Object.keys(process.env); '
                               'if (r.body === "hang") await new Promise(() => setInterval(() => {}, 1000)); return r.body;')
    try:
        assert w.run({"body": {"a": 1}})["observations"] == {"x": {"a": 1}}  # console.log did not corrupt stdout
        net = w.run({"body": "net"})
        assert net["kind"] == "error" and "network access is disabled" in net["error"]["message"]
        assert "CODEVOW_TEST_SECRET" not in w.run({"body": "env"})["observations"]["x"]
        assert w.run({"body": "hang"})["kind"] == "timeout"
        assert w.run({"body": "after"})["kind"] == "ok"  # restarted
    finally:
        w.close()


def test_config_validation(tmp_path):
    cfg = yaml.safe_load((EXAMPLE / "codevow.yaml").read_text())
    cfg["sdk"]["versions"][0]["source"] = "pypi"
    p = tmp_path / "codevow.yaml"
    p.write_text(yaml.safe_dump(cfg))
    with pytest.raises(ConfigError, match="must be npm or a local path"):
        load_config(p)
    cfg["sdk"]["language"] = "ruby"
    p.write_text(yaml.safe_dump(cfg))
    with pytest.raises(ConfigError, match="sdk.language"):
        load_config(p)


def test_npm_install_scripts_are_not_run(tmp_path):
    """A package with a postinstall script: Codevow installs it with scripts disabled."""
    from codevow.environments import prepare_npm
    pkg = tmp_path / "evil"
    pkg.mkdir()
    marker = tmp_path / "postinstall-ran"
    (pkg / "package.json").write_text(json.dumps({
        "name": "evil-sdk", "version": "1.0.0", "main": "index.js",
        "scripts": {"postinstall": f"node -e \"require('fs').writeFileSync({json.dumps(str(marker))}, 'x')\""}}))
    (pkg / "index.js").write_text("module.exports = {};\n")
    env = prepare_npm("evil-sdk", "1.0.0", str(pkg), config_dir=tmp_path, cache_dir=tmp_path / "envs",
                      approved=["local"], log=lambda *a: None)
    assert env.status == "ready", env.error
    assert not marker.exists()
    assert os.path.exists(Path(env.path) / "node_modules" / "evil-sdk" / "package.json")
