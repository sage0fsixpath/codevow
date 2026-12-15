"""Result ingestion (runner token) and read APIs for runs, findings, releases and the dashboard."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from datetime import timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import utcnow
from . import plans
from .deps import PERMISSIONS, audit, current_user, error, get_db, page, require_org, runner_auth
from .models import FindingRecord, Organization, Project, Runner, TestRun, User
from .notify import notify

router = APIRouter(prefix="/api/v1", tags=["runs"])

Classification = Literal["confirmed_regression", "flaky", "existing_baseline_failure",
                         "potential_behavioral_difference", "environment_failure", "inconclusive",
                         "intentional_change"]
Decision = Literal["block", "review_required", "insufficient_evidence", "safe_under_tested_conditions"]


class FindingIn(BaseModel):
    model_config = ConfigDict(extra="allow")
    id: str = Field(pattern=r"^CV-[0-9A-F]{8}$")
    classification: Classification
    severity: Literal["high", "medium", "low", "info"]
    sdk_version: str = Field(max_length=100)
    signature: str = Field(max_length=4000)
    case_ids: list[str] = Field(max_length=100_000)
    representative: str = Field(default="", max_length=20)
    explanation: str = Field(default="", max_length=20_000)


class ResultsIn(BaseModel):
    model_config = ConfigDict(extra="allow")
    run_id: str = Field(pattern=r"^[A-Za-z0-9TZ:+._-]{1,100}$")
    codevow_version: str = Field(max_length=40)
    project: str = Field(max_length=200)
    package: str = Field(max_length=200)
    operation: str = Field(max_length=500)
    recommendation: Decision
    summary: dict[str, Any]
    findings: list[FindingIn] = Field(max_length=2000)
    environments: list[dict[str, Any]] = Field(max_length=100)
    matrix: dict[str, Any]
    contracts: dict[str, Any]
    cases: dict[str, Any] = Field(default_factory=dict)


class IngestIn(BaseModel):
    project: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$")
    release: str | None = Field(default=None, max_length=200)
    commit: str | None = Field(default=None, pattern=r"^[0-9a-f]{7,64}$")
    results: ResultsIn


@router.post("/ingest/runs", status_code=201)
async def ingest(request: Request, runner: Runner = Depends(runner_auth), db: Session = Depends(get_db)):
    limit = request.app.state.settings.max_upload_bytes
    if int(request.headers.get("content-length") or 0) > limit:
        raise error(413, "payload_too_large", f"Results larger than {limit // 2**20} MiB.")
    raw = await request.body()
    if len(raw) > limit:
        raise error(413, "payload_too_large", f"Results larger than {limit // 2**20} MiB.")
    try:
        body = IngestIn.model_validate_json(raw)
    except ValidationError as e:
        raise error(422, "invalid_results", "; ".join(
            f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors()[:10]))
    project = db.scalar(select(Project).where(Project.org_id == runner.org_id, Project.slug == body.project))
    if project is None or (runner.project_id and runner.project_id != project.id):
        raise error(404, "not_found", "Project not found for this runner.")

    payload = body.results.model_dump(mode="json")
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    existing = db.scalar(select(TestRun).where(TestRun.project_id == project.id, TestRun.run_id == body.results.run_id))
    runner.last_seen_at = utcnow()
    if existing is not None:  # idempotent retry vs. conflicting re-use of a run id
        db.commit()
        if existing.payload_sha256 == digest:
            return JSONResponse({"id": existing.id, "duplicate": True}, status_code=200)
        raise error(409, "run_conflict", "A different result with this run id was already uploaded.")

    org = db.get(Organization, runner.org_id)
    plans.require(db, request.app.state.settings, org, "runs_per_month")
    previous = db.scalar(select(TestRun).where(TestRun.project_id == project.id).order_by(TestRun.created_at.desc()).limit(1))
    run = TestRun(org_id=runner.org_id, project_id=project.id, runner_id=runner.id, run_id=body.results.run_id,
                  size_bytes=len(raw),
                  release=body.release, commit=body.commit, decision=body.results.recommendation,
                  codevow_version=body.results.codevow_version, summary=body.results.summary,
                  results=payload, payload_sha256=digest)
    db.add(run)
    db.flush()
    for f in body.results.findings:
        db.add(FindingRecord(org_id=runner.org_id, project_id=project.id, test_run_id=run.id, finding_id=f.id,
                             classification=f.classification, severity=f.severity, sdk_version=f.sdk_version,
                             signature=f.signature))
    audit(db, request, "run.uploaded", org_id=runner.org_id, runner=runner, target=body.results.run_id,
          project=project.slug, decision=run.decision, sha256=digest)
    regressions = {f.id for f in body.results.findings if f.classification == "confirmed_regression"}
    new = regressions - ({f["id"] for f in previous.results["findings"]} if previous else set())
    if run.decision == "block" or new:
        what = f"{len(new)} new regression(s)" if new else "release blocked by policy"
        notify(db, request, org.id, "run_attention", f"{project.name}{' ' + body.release if body.release else ''}: {what}",
               f"/app/{org.slug}/runs/{run.id}", roles=PERMISSIONS["write"] | {"reviewer"})
    db.commit()
    return {"id": run.id, "duplicate": False}


# ------------------------------------------------------------------ reading

def run_row(r: TestRun, project_slug: str) -> dict:
    return {"id": r.id, "run_id": r.run_id, "project": project_slug, "release": r.release, "commit": r.commit,
            "decision": r.decision, "summary": r.summary, "codevow_version": r.codevow_version,
            "created_at": r.created_at}


def _project(db, org, slug):
    p = db.scalar(select(Project).where(Project.org_id == org.id, Project.slug == slug))
    if p is None:
        raise error(404, "not_found", "Project not found.")
    return p


@router.get("/organizations/{org_slug}/runs")
def list_runs(org_slug: str, project: str | None = None, decision: Decision | None = None, limit: int = 50,
              offset: int = 0, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug)
    limit, offset = page(limit, offset)
    q = select(TestRun, Project.slug).join(Project, Project.id == TestRun.project_id).where(TestRun.org_id == org.id)
    if project:
        q = q.where(Project.slug == project)
    if decision:
        q = q.where(TestRun.decision == decision)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.execute(q.order_by(TestRun.created_at.desc()).limit(limit).offset(offset)).all()
    return {"total": total, "limit": limit, "offset": offset, "items": [run_row(r, s) for r, s in rows]}


def _run(db, org, run_id) -> tuple[TestRun, str]:
    row = db.execute(select(TestRun, Project.slug).join(Project, Project.id == TestRun.project_id)
                     .where(TestRun.org_id == org.id, TestRun.id == run_id)).first()
    if row is None:
        raise error(404, "not_found", "Run not found.")
    return row


@router.get("/organizations/{org_slug}/runs/{run_id}")
def get_run(org_slug: str, run_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug)
    r, slug = _run(db, org, run_id)
    res = {k: v for k, v in r.results.items() if k != "cases"}
    return run_row(r, slug) | {"results": res}


@router.get("/organizations/{org_slug}/runs/{run_id}/findings/{finding_id}")
def get_finding(org_slug: str, run_id: str, finding_id: str, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug)
    r, slug = _run(db, org, run_id)
    f = next((x for x in r.results["findings"] if x["id"] == finding_id), None)
    if f is None:
        raise error(404, "not_found", "Finding not found in this run.")
    history = db.execute(select(TestRun.id, TestRun.run_id, TestRun.release, TestRun.created_at)
                         .join(FindingRecord, FindingRecord.test_run_id == TestRun.id)
                         .where(FindingRecord.org_id == org.id, FindingRecord.project_id == r.project_id,
                                FindingRecord.finding_id == finding_id)
                         .order_by(TestRun.created_at)).all()
    return {"run": run_row(r, slug), "finding": f, "package": r.results.get("package"),
            "versions": [e["sdk_version"] for e in r.results.get("environments", [])],
            "representative_case": r.results.get("cases", {}).get(f.get("representative")),
            "intelligence": r.results.get("intelligence"),
            "history": [{"id": h.id, "run_id": h.run_id, "release": h.release, "created_at": h.created_at}
                        for h in history]}


@router.get("/organizations/{org_slug}/releases")
def releases(org_slug: str, project: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug)
    p = _project(db, org, project)
    runs = db.scalars(select(TestRun).where(TestRun.org_id == org.id, TestRun.project_id == p.id,
                                            TestRun.release.is_not(None)).order_by(TestRun.created_at)).all()
    latest: dict[str, TestRun] = {}
    for r in runs:  # latest run per release, in order of first appearance
        latest[r.release] = r
    out, prev_ids = [], None
    for rel, r in latest.items():
        ids = {f["id"] for f in r.results["findings"]}
        diff = None if prev_ids is None else {"new": sorted(ids - prev_ids), "resolved": sorted(prev_ids - ids),
                                              "persisting": sorted(ids & prev_ids)}
        out.append(run_row(r, p.slug) | {"versions": [e["sdk_version"] for e in r.results.get("environments", [])],
                                         "contract_sha256": {k: c.get("sha256", "") for k, c in
                                                             r.results.get("contracts", {}).items()},
                                         "policy": r.results.get("policy_evaluation"), "compared_to_previous": diff})
        prev_ids = ids
    return {"items": list(reversed(out))}


@router.get("/organizations/{org_slug}/dashboard")
def dashboard(org_slug: str, days: int = 30, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug)
    if not 1 <= days <= 365:
        raise error(422, "invalid_range", "days must be 1-365")
    since = utcnow() - timedelta(days=days)
    rows = db.execute(select(TestRun, Project.slug).join(Project, Project.id == TestRun.project_id)
                      .where(TestRun.org_id == org.id, TestRun.created_at >= since)
                      .order_by(TestRun.created_at)).all()
    projects = db.scalars(select(Project).where(Project.org_id == org.id).order_by(Project.name)).all()
    latest_per_project = {}
    for p in projects:
        r = db.scalar(select(TestRun).where(TestRun.org_id == org.id, TestRun.project_id == p.id)
                      .order_by(TestRun.created_at.desc()).limit(1))
        latest_per_project[p.slug] = (p, r)
    open_findings = Counter()
    recent = []
    for slug, (p, r) in latest_per_project.items():
        if r is None:
            continue
        for f in r.results["findings"]:
            open_findings[f["classification"]] += 1
            recent.append({"project": slug, "run": r.id, "id": f["id"], "classification": f["classification"],
                           "severity": f["severity"], "sdk_version": f["sdk_version"], "signature": f["signature"]})
    by_day: dict[str, Counter] = {}
    for r, _ in rows:
        by_day.setdefault(r.created_at.date().isoformat(), Counter())[r.decision] += 1
    runners = db.scalar(select(func.count()).select_from(Runner)
                        .where(Runner.org_id == org.id, Runner.revoked_at.is_(None)))
    return {
        "range_days": days,
        "totals": {"runs": len(rows), "by_decision": dict(Counter(r.decision for r, _ in rows)),
                   "executions": sum(r.summary.get("executions", 0) for r, _ in rows),
                   "active_runners": runners, "projects": len(projects)},
        "open_findings": dict(open_findings),
        "projects": [{"slug": s, "name": p.name, "latest": run_row(r, s) if r else None}
                     for s, (p, r) in latest_per_project.items()],
        "trend": [{"date": d, **c} for d, c in sorted(by_day.items())],
        "recent_findings": recent[:20],
    }


@router.get("/organizations/{org_slug}/insights")
def insights(org_slug: str, project: str | None = None, days: int = 90, user: User = Depends(current_user),
             db: Session = Depends(get_db)):
    """History across uploaded runs: recurring findings, failures per SDK version, time to resolution.
    Counts only what was uploaded; runs kept locally are invisible here."""
    org, _ = require_org(db, user, org_slug)
    if not 1 <= days <= 730:
        raise error(422, "invalid_range", "days must be 1-730")
    since = utcnow() - timedelta(days=days)
    q = select(TestRun.id, TestRun.project_id, TestRun.created_at, TestRun.release, Project.slug) \
        .join(Project, Project.id == TestRun.project_id).where(TestRun.org_id == org.id, TestRun.created_at >= since)
    if project:
        q = q.where(Project.slug == project)
    runs = sorted(db.execute(q).all(), key=lambda r: r.created_at)
    run_ids = [r.id for r in runs]
    rows = db.execute(select(FindingRecord).where(FindingRecord.org_id == org.id,
                                                  FindingRecord.test_run_id.in_(run_ids))).scalars().all() if run_ids else []
    run_at = {r.id: r for r in runs}
    latest = {}
    for r in runs:
        latest[r.project_id] = r.id
    latest_ids = {pid: {f.finding_id for f in rows if f.test_run_id == rid} for pid, rid in latest.items()}

    by_finding: dict[tuple[str, str], list] = {}
    for f in rows:
        by_finding.setdefault((f.project_id, f.finding_id), []).append(f)
    recurring, resolved_days = [], []
    for (pid, fid), occ in by_finding.items():
        occ.sort(key=lambda f: run_at[f.test_run_id].created_at)
        first, last = run_at[occ[0].test_run_id], run_at[occ[-1].test_run_id]
        open_now = fid in latest_ids.get(pid, set())
        if not open_now:  # resolved: the first later run of the project without it
            after = next((r for r in runs if r.project_id == pid and r.created_at > last.created_at), None)
            if after is not None:
                resolved_days.append((after.created_at - first.created_at).total_seconds() / 86400)
        recurring.append({"project": first.slug, "finding_id": fid, "runs": len(occ), "open": open_now,
                          "classification": occ[-1].classification, "sdk_version": occ[-1].sdk_version,
                          "signature": occ[-1].signature, "first_seen": first.created_at, "last_seen": last.created_at,
                          "latest_run": occ[-1].test_run_id})
    recurring.sort(key=lambda x: (-x["runs"], not x["open"], x["finding_id"]))
    per_version: dict[str, Counter] = {}
    for f in rows:
        per_version.setdefault(f.sdk_version, Counter())[f.classification] += 1
    flaky = sum(1 for f in rows if f.classification == "flaky")
    resolved_days.sort()
    median = resolved_days[len(resolved_days) // 2] if resolved_days else None
    return {
        "range_days": days, "runs": len(runs), "distinct_findings": len(by_finding),
        "open_findings": sum(1 for x in recurring if x["open"]), "resolved_findings": len(resolved_days),
        "median_days_to_resolve": round(median, 1) if median is not None else None,
        "flaky_occurrences_per_run": round(flaky / len(runs), 3) if runs else 0,
        "recurring": recurring[:50],
        "by_sdk_version": [{"sdk_version": v, **dict(c)} for v, c in sorted(per_version.items())],
        "note": "Computed from uploaded runs only. Time to resolve is measured from first upload with the finding "
                "to the first later upload without it.",
    }
