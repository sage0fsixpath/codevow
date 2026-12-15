"""Codevow worker. Runs INSIDE an SDK environment, executed as a script (never imported by the engine).

Standard library only: the SDK venv does not have Codevow installed.
Protocol (JSON lines on stdin/stdout, see ADR 0002):
  -> {"adapter": path, "package": name, "config": {...}, "deny_network": true}
  <- {"ready": true, "package_version": "...", "python": "..."}  or {"ready": false, "error": {...}}
  -> {"id": "...", "response": {"status": 200, "headers": {...}, "body": ...}}
  <- {"id": "...", "kind": "ok"|"error", "observations": {...} | "error": {...}, "duration_ms": 1.2}
"""
import importlib.metadata
import importlib.util
import json
import socket
import sys
import time
import traceback

MAX_MESSAGE = 2000


def _deny_network():
    def blocked(*_a, **_k):
        raise PermissionError("network access is disabled inside the Codevow worker")

    socket.socket.connect = blocked
    socket.socket.connect_ex = blocked
    socket.create_connection = blocked
    socket.getaddrinfo = blocked


def _error(exc, adapter=None):
    tb = traceback.extract_tb(exc.__traceback__)
    signature = None
    if adapter is not None and hasattr(adapter, "failure_signature"):
        try:
            signature = adapter.failure_signature(exc)
        except Exception:  # a broken signature hook must not hide the real failure
            signature = None
    if not signature:
        where = tb[-1].name if tb else "?"
        signature = f"{type(exc).__module__}.{type(exc).__qualname__}@{where}"
    return {
        "type": f"{type(exc).__module__}.{type(exc).__qualname__}",
        "message": str(exc)[:MAX_MESSAGE],
        "signature": signature,
        "traceback": "".join(traceback.format_list(tb[-8:]))[-4 * MAX_MESSAGE:],
    }


def main():
    out = sys.stdout
    sys.stdout = sys.stderr  # adapter/SDK prints must not corrupt the protocol

    def send(obj):
        out.write(json.dumps(obj, default=repr) + "\n")
        out.flush()

    init = json.loads(sys.stdin.readline())
    if init.get("deny_network", True):
        _deny_network()
    try:
        spec = importlib.util.spec_from_file_location("codevow_adapter", init["adapter"])
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        adapter = module.Adapter()
        adapter.initialize(init.get("config") or {})
        version = importlib.metadata.version(init["package"])
    except BaseException as e:  # noqa: BLE001 - report every startup failure to the engine
        send({"ready": False, "error": _error(e)})
        return
    send({"ready": True, "package_version": version, "python": sys.version.split()[0]})

    for line in sys.stdin:
        req = json.loads(line)
        t0 = time.perf_counter()
        try:
            result = adapter.decode_response(req["response"])
            obs = adapter.extract_observations(adapter.normalize_result(result))
            reply = {"id": req["id"], "kind": "ok", "observations": json.loads(json.dumps(obs, default=repr))}
        except Exception as e:
            reply = {"id": req["id"], "kind": "error", "error": _error(e, adapter)}
        reply["duration_ms"] = round((time.perf_counter() - t0) * 1000, 3)
        send(reply)


if __name__ == "__main__":
    main()
