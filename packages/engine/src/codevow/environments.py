"""One virtual environment per SDK version. A venv isolates dependencies; it is NOT a sandbox."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

INSTALL_TIMEOUT = 900
SKIP_DIRS = {"__pycache__", "build", "dist", ".git", ".venv"}


@dataclass
class Environment:
    sdk_version: str
    source: str            # "pypi" or the resolved local path
    source_kind: str       # "pypi" | "local"
    key: str
    path: str
    python: str = ""
    runtime: str = ""
    status: str = "pending"  # ready | install_failed | not_approved | missing_source
    error: str = ""
    artifact_sha256: str = ""
    freeze: list[str] = field(default_factory=list)
    cached: bool = False
    language: str = "python"
    runner: list[str] = field(default_factory=list)  # argv prefix that runs a script in this environment


def runner_for(env: "Environment") -> list[str]:
    return env.runner or [env.python, "-I"]


def tree_hash(path: Path) -> str:
    h = hashlib.sha256()
    if path.is_file():
        h.update(path.read_bytes())
        return h.hexdigest()
    for p in sorted(path.rglob("*")):
        rel = p.relative_to(path)
        if any(part in SKIP_DIRS or part.endswith(".egg-info") for part in rel.parts) or p.suffix == ".pyc":
            continue
        if p.is_file():
            h.update(rel.as_posix().encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


def _venv_python(venv: Path) -> Path:
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def _runtime(python: str) -> str:
    out = subprocess.run([python, "-c", "import sys,platform;print(platform.python_implementation(),sys.version.split()[0])"],
                         capture_output=True, text=True, timeout=60)
    return out.stdout.strip()


def prepare(package: str, version: str, source: str, *, config_dir: Path, cache_dir: Path,
            approved: list[str], base_python: str | None = None, log=print) -> Environment:
    base_python = base_python or sys.executable
    kind = "pypi" if source == "pypi" else "local"
    if kind == "local":
        src = (config_dir / source).resolve()
        target, identity = str(src), (tree_hash(src) if src.exists() else "")
    else:
        target, identity = f"{package}=={version}", f"{package}=={version}"
    runtime = _runtime(base_python)
    key = hashlib.sha256(json.dumps([package, version, kind, identity, runtime, base_python]).encode()).hexdigest()
    venv = cache_dir / f"{package}-{version}-{key[:12]}"
    env = Environment(version, target, kind, key, str(venv), runtime=runtime)

    if kind not in approved:
        env.status, env.error = "not_approved", f"source kind {kind!r} is not in execution.approved_sources"
        return env
    if kind == "local" and not identity:
        env.status, env.error = "missing_source", f"local source {target} does not exist"
        return env

    marker = venv / "codevow-env.json"
    if marker.exists():
        cached = Environment(**json.loads(marker.read_text(encoding="utf-8")))
        if cached.status == "ready":
            cached.cached = True
            return cached

    log(f"  preparing environment for {package}=={version} ({kind}) ...")
    shutil.rmtree(venv, ignore_errors=True)
    venv.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run([base_python, "-m", "venv", str(venv)], check=True, capture_output=True, text=True, timeout=300)
        py = str(_venv_python(venv))
        report = venv / "pip-report.json"
        # Install inherits the user's environment on purpose: proxies / index config, same trust as `pip install`.
        proc = subprocess.run([py, "-m", "pip", "install", "--disable-pip-version-check", "--no-input",
                               "--report", str(report), target],
                              capture_output=True, text=True, timeout=INSTALL_TIMEOUT)
        if proc.returncode != 0:
            env.status, env.error = "install_failed", (proc.stderr or proc.stdout)[-4000:]
            shutil.rmtree(venv, ignore_errors=True)
            return env
        env.python = py
        env.artifact_sha256 = identity if kind == "local" else _report_hash(report, package)
        env.freeze = subprocess.run([py, "-m", "pip", "freeze", "--disable-pip-version-check"],
                                    capture_output=True, text=True, timeout=120).stdout.splitlines()
        env.status = "ready"
        marker.write_text(json.dumps(asdict(env), indent=2), encoding="utf-8")
    except (subprocess.SubprocessError, OSError) as e:
        env.status, env.error = "install_failed", f"{type(e).__name__}: {e}"
        shutil.rmtree(venv, ignore_errors=True)
    return env


def _report_hash(report: Path, package: str) -> str:
    try:
        data = json.loads(report.read_text(encoding="utf-8"))
        for item in data.get("install", []):
            if item["metadata"]["name"].lower().replace("_", "-") == package.lower().replace("_", "-"):
                hashes = item["download_info"].get("archive_info", {}).get("hashes", {})
                return hashes.get("sha256", "")
    except (OSError, KeyError, ValueError):
        pass
    return ""


# ------------------------------------------------------------------ JavaScript / TypeScript (npm)

NODE_FILES = Path(__file__).with_name("node")
WORKER_FILE_NAME = "codevow-worker.mjs"


def _npm() -> str:
    npm = shutil.which("npm")
    if not npm:
        raise FileNotFoundError("npm not found on PATH; install Node.js 20+ to test JavaScript SDKs")
    return npm


def prepare_npm(package: str, version: str, source: str, *, config_dir: Path, cache_dir: Path,
                approved: list[str], log=print) -> Environment:
    """One node_modules per SDK version. Install scripts are disabled: no package code runs at install."""
    kind = "npm" if source == "npm" else "local"
    node = shutil.which("node") or "node"
    if kind == "local":
        src = (config_dir / source).resolve()
        target, identity = str(src), (tree_hash(src) if src.exists() else "")
    else:
        target, identity = f"{package}@{version}", f"{package}@{version}"
    try:
        runtime = "Node " + subprocess.run([node, "--version"], capture_output=True, text=True, timeout=30).stdout.strip()
    except OSError:
        runtime = "Node (not found)"
    key = hashlib.sha256(json.dumps(["npm", package, version, kind, identity, runtime]).encode()).hexdigest()
    safe = package.replace("/", "__").replace("@", "")
    envdir = cache_dir / f"npm-{safe}-{version}-{key[:12]}"
    env = Environment(version, target, kind, key, str(envdir), runtime=runtime, language="javascript")

    if kind not in approved:
        env.status, env.error = "not_approved", f"source kind {kind!r} is not in execution.approved_sources"
        return env
    if kind == "local" and not identity:
        env.status, env.error = "missing_source", f"local source {target} does not exist"
        return env
    marker = envdir / "codevow-env.json"
    if marker.exists():
        cached = Environment(**json.loads(marker.read_text(encoding="utf-8")))
        if cached.status == "ready":
            cached.cached = True
            return cached

    log(f"  preparing environment for {package}@{version} ({kind}) ...")
    shutil.rmtree(envdir, ignore_errors=True)
    envdir.mkdir(parents=True)
    try:
        npm = _npm()
        (envdir / "package.json").write_text('{"name": "codevow-env", "private": true}\n', encoding="utf-8")
        flags = ["--ignore-scripts", "--no-audit", "--no-fund", "--save-exact", "--loglevel=error"]
        if kind == "local":  # pack first: installing a folder would symlink it instead of copying
            packed = subprocess.run([npm, "pack", target, "--pack-destination", str(envdir), "--ignore-scripts", "--json"],
                                    cwd=envdir, capture_output=True, text=True, timeout=300)
            if packed.returncode != 0:
                raise RuntimeError(packed.stderr[-4000:])
            tarball = envdir / json.loads(packed.stdout)[0]["filename"]
            env.artifact_sha256 = hashlib.sha256(tarball.read_bytes()).hexdigest()
            target = str(tarball)
        proc = subprocess.run([npm, "install", *flags, target], cwd=envdir, capture_output=True, text=True, timeout=INSTALL_TIMEOUT)
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout)[-4000:])
        meta = json.loads((envdir / "node_modules" / package / "package.json").read_text(encoding="utf-8"))
        if meta.get("version") != version:
            raise RuntimeError(f"installed {package}@{meta.get('version')}, expected {version}")
        lock = json.loads((envdir / "package-lock.json").read_text(encoding="utf-8")).get("packages", {})
        if kind == "npm":
            env.artifact_sha256 = lock.get(f"node_modules/{package}", {}).get("integrity", "")
        env.freeze = sorted(f"{k.split('node_modules/')[-1]}@{v.get('version')}" for k, v in lock.items() if k)
        for f in ("worker.mjs", "load.mjs"):  # resolution of bare imports happens next to these files
            shutil.copy(NODE_FILES / f, envdir / f"codevow-{f}")
        env.python = node
        env.runner = [node]
        env.status = "ready"
        marker.write_text(json.dumps(asdict(env), indent=2), encoding="utf-8")
    except (RuntimeError, OSError, subprocess.SubprocessError, ValueError, KeyError) as e:
        env.status, env.error = "install_failed", f"{type(e).__name__}: {e}"[-4000:]
        shutil.rmtree(envdir, ignore_errors=True)
    return env
