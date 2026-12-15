"""Upload a run's results to a Codevow server (outbound HTTPS from the runner; nothing listens locally)."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from urllib.parse import urlparse

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


class UploadError(RuntimeError):
    pass


def build_payload(results: dict, project: str, release: str | None = None, commit: str | None = None,
                  include_all_cases: bool = False) -> dict:
    """Privacy by default: only the cases that findings point to are sent, not the whole case set."""
    res = dict(results)
    res.pop("artifacts", None)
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
    req = urllib.request.Request(check_server(server) + "/api/v1/ingest/runs", method="POST",
                                 data=json.dumps(payload).encode(),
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
