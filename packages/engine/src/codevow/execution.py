"""Drives a worker process inside one SDK environment."""
from __future__ import annotations

import json
import os
import queue
import subprocess
import tempfile
import threading
from pathlib import Path

from .generate import canonical

WORKER_PATH = str(Path(__file__).with_name("worker.py"))
_PASS_ENV = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL")


class WorkerError(RuntimeError):
    pass


def minimal_env() -> dict:
    """No inherited tokens or credentials reach SDK/adapter code."""
    env = {k: os.environ[k] for k in _PASS_ENV if k in os.environ}
    env.update(PYTHONHASHSEED="0", PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    return env


class Worker:
    def __init__(self, python: str, adapter: str, package: str, config: dict | None = None,
                 timeout: float = 30.0, deny_network: bool = True, command: list[str] | None = None):
        # command: full argv that starts a worker (JavaScript environments); default runs worker.py.
        self.command = command
        self.python, self.adapter, self.package = python, adapter, package
        self.config, self.timeout, self.deny_network = config or {}, timeout, deny_network
        self.proc: subprocess.Popen | None = None
        self.ready: dict = {}
        self.cache: dict[str, dict] = {}
        self.executions = 0
        self._seq = 0

    def start(self) -> dict:
        self._workdir = tempfile.TemporaryDirectory(prefix="codevow-worker-", ignore_cleanup_errors=True)
        self.proc = subprocess.Popen(
            self.command or [self.python, "-I", WORKER_PATH], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, cwd=self._workdir.name, env=minimal_env(),
            text=True, encoding="utf-8", bufsize=1)
        self._lines: queue.Queue = queue.Queue()
        self._stderr: list[str] = []
        threading.Thread(target=self._pump, args=(self.proc.stdout, self._lines), daemon=True).start()
        threading.Thread(target=self._drain, daemon=True).start()
        self._send({"adapter": self.adapter, "package": self.package, "config": self.config,
                    "deny_network": self.deny_network})
        msg = self._recv(self.timeout)
        if msg is None or not msg.get("ready"):
            err = (msg or {}).get("error") or {"message": "worker did not start", "stderr": self.stderr_tail()}
            self.close()
            raise WorkerError(json.dumps(err))
        self.ready = msg
        return msg

    @staticmethod
    def _pump(stream, q):
        for line in stream:
            q.put(line)
        q.put(None)

    def _drain(self):
        for line in self.proc.stderr:
            self._stderr.append(line)
            del self._stderr[:-200]

    def stderr_tail(self) -> str:
        return "".join(self._stderr[-40:])

    def _send(self, obj):
        self.proc.stdin.write(json.dumps(obj) + "\n")
        self.proc.stdin.flush()

    def _recv(self, timeout):
        try:
            line = self._lines.get(timeout=timeout)
        except queue.Empty:
            return "timeout"
        return None if line is None else json.loads(line)

    def run(self, response: dict, fresh: bool = False) -> dict:
        """Execute one mock response. Cached by content unless fresh=True."""
        key = canonical(response)
        if not fresh and key in self.cache:
            return self.cache[key]
        if self.proc is None or self.proc.poll() is not None:
            self.start()
        self._seq += 1
        self.executions += 1
        try:
            self._send({"id": str(self._seq), "response": response})
            msg = self._recv(self.timeout)
        except OSError:
            msg = None
        if msg == "timeout":
            result = {"kind": "timeout", "error": {"signature": "codevow.timeout",
                                                   "message": f"no result within {self.timeout}s"}}
            self.close(kill=True)
        elif msg is None:
            result = {"kind": "crash", "error": {"signature": "codevow.worker_crash",
                                                 "message": "worker exited", "stderr": self.stderr_tail()}}
            self.close()
        else:
            result = msg
            result.pop("id", None)
        self.cache[key] = result
        return result

    def close(self, kill: bool = False):
        if self.proc is not None:
            if kill:
                self.proc.kill()
            try:
                self.proc.stdin.close()
            except OSError:
                pass
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
            self.proc = None
        wd = getattr(self, "_workdir", None)
        if wd is not None:
            wd.cleanup()
            self._workdir = None
