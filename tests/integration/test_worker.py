"""Worker isolation behaviour, using the current interpreter as the 'SDK environment'."""
import sys

import pytest

from codevow.execution import Worker, WorkerError

ADAPTER = '''
import os, socket, time
class Adapter:
    def initialize(self, config): pass
    def decode_response(self, response):
        body = response["body"]
        print("noise on stdout must not break the protocol")
        if body == "hang":
            time.sleep(30)
        if body == "net":
            socket.create_connection(("example.com", 80), timeout=2)
        if body == "env":
            return sorted(os.environ)
        if body == "boom":
            raise ValueError("bad value 123")
        return body
    def normalize_result(self, r): return r
    def extract_observations(self, r): return {"value": r}
'''


@pytest.fixture
def worker(tmp_path):
    a = tmp_path / "adapter.py"
    a.write_text(ADAPTER)
    w = Worker(sys.executable, str(a), "jsonschema", timeout=3)
    w.start()
    yield w
    w.close()


def resp(body):
    return {"status": 200, "headers": {}, "body": body}


def test_ok_and_error_and_default_signature(worker):
    assert worker.run(resp({"x": 1})) == {"kind": "ok", "observations": {"value": {"x": 1}},
                                          "duration_ms": worker.run(resp({"x": 1}))["duration_ms"]}
    r = worker.run(resp("boom"))
    assert r["kind"] == "error" and r["error"]["signature"] == "builtins.ValueError@decode_response"


def test_secrets_not_inherited(worker, monkeypatch):
    monkeypatch.setenv("CODEVOW_TEST_SECRET", "s3cr3t")
    worker.close()
    worker.start()
    keys = worker.run(resp("env"))["observations"]["value"]
    assert "CODEVOW_TEST_SECRET" not in keys and not any("TOKEN" in k for k in keys)


def test_network_denied(worker):
    r = worker.run(resp("net"))
    assert r["kind"] == "error" and "network access is disabled" in r["error"]["message"]


def test_timeout_is_reported_and_worker_recovers(worker):
    worker.timeout = 1
    assert worker.run(resp("hang"))["kind"] == "timeout"
    worker.timeout = 10
    assert worker.run(resp("after"))["kind"] == "ok"


def test_broken_adapter_fails_at_start(tmp_path):
    a = tmp_path / "adapter.py"
    a.write_text("raise ImportError('sdk missing')")
    with pytest.raises(WorkerError, match="sdk missing"):
        Worker(sys.executable, str(a), "jsonschema", timeout=10).start()


def test_cache_and_fresh(worker):
    worker.run(resp(1))
    n = worker.executions
    worker.run(resp(1))
    assert worker.executions == n
    worker.run(resp(1), fresh=True)
    assert worker.executions == n + 1
