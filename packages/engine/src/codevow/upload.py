"""Upload a run's results to a Codevow server (outbound HTTPS from the runner; nothing listens locally)."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from pathlib import PurePath
from urllib.parse import quote, urlparse

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

def clean_freeze(freeze: list[str]) -> list[str]:
    """`pkg @ file:///home/alice/...` -> `pkg @ <local>`. Also repairs older whitespace-split entries."""
    out = []
    for e in freeze:
        if e == "@" or e.startswith("file:"):
            if e.startswith("file:") and out:
                out[-1] = f"{out[-1]} @ <local>"
            continue
        out.append(e.split(" @ file:")[0] + " @ <local>" if " @ file:" in e else e)
    return out

# Absolute paths (Windows drive or POSIX home/system roots) reduced to their file name.
_PATH = re.compile(r"(?:(?<![A-Za-z])[A-Za-z]:[\\/]|/(?:home|Users|root|tmp|var|opt|usr|private|mnt|srv|workspace)/)[^\s\"'<>|]*")


def scrub_text(text: str) -> str:
    return _PATH.sub(lambda m: PurePath(m.group(0).replace("\\", "/")).name or "<path>", text)


def scrub_paths(node):
    """Remove directory parts of absolute paths from diagnostic text, recursively, in place."""
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(v, str) and k in ("traceback", "message", "error", "stderr"):
                node[k] = scrub_text(v)
            elif k not in ("body", "reduced"):
                scrub_paths(v)
    elif isinstance(node, list):
        for v in node:
            scrub_paths(v)



class UploadError(RuntimeError):
    pass


def build_payload(results: dict, project: str, release: str | None = None, commit: str | None = None,
                  include_all_cases: bool = False) -> dict:
    """Privacy by default: only the cases that findings point to are sent, not the whole case set."""
    res = json.loads(json.dumps(results))
    # Local file paths often contain user names; the server needs none of them.
    for k in ("artifacts", "config", "reproduce"):
        res.pop(k, None)
    for c in res.get("contracts", {}).values():
        c["path"] = PurePath(c.get("path", "")).name
    for e in res.get("environments", []):
        e.pop("path", None)
        e.pop("python", None)
        if e.get("source_kind") == "local":
            e["source"] = PurePath(e.get("source", "")).name
        e["freeze"] = clean_freeze(e.get("freeze", []))
    for f in res.get("findings", []):
        f["regression_test"] = PurePath(f.get("regression_test") or "").name
    scrub_paths(res)
    if not include_all_cases:
        keep = {f.get("representative") for f in res.get("findings", [])}
        res["cases"] = {k: v for k, v in res.get("cases", {}).items() if k in keep}
    return {"project": project, "release": release, "commit": commit, "results": res}


def check_server(url: str) -> str:
    u = urlparse(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise UploadError(f"server must be an http(s) URL, got {url!r}")
    if u.scheme == "http" and u.hostname not in LOCAL_HOSTS:
        raise UploadError("refusing to send a runner token over plain http to a non-local server; use https")
    return url.rstrip("/")


def upload(server: str, token: str, payload: dict, timeout: float = 60) -> dict:
    return _call(server, token, "/api/v1/ingest/runs", payload, timeout)


def pull_exceptions(server: str, token: str, project: str, timeout: float = 60) -> dict:
    return _call(server, token, f"/api/v1/runner/exceptions?project={quote(project)}", None, timeout)


def _call(server: str, token: str, path: str, payload: dict | None, timeout: float) -> dict:
    req = urllib.request.Request(check_server(server) + path, method="POST" if payload is not None else "GET",
                                 data=json.dumps(payload).encode() if payload is not None else None,
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                                          "User-Agent": "codevow-cli"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read())["error"]["message"]
        except (ValueError, KeyError, TypeError):
            detail = e.reason
        raise UploadError(f"server answered {e.code}: {detail}") from None
    except urllib.error.URLError as e:
        raise UploadError(f"cannot reach {server}: {e.reason}") from None
