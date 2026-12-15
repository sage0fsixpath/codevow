"""Notifications, shared reports, policy exceptions, usage/billing, privacy (export, deletion, retention)."""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import time
from datetime import date, timedelta
from pathlib import PurePath

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from . import plans
from .db import utcnow
from .deps import PERMISSIONS, audit, current_user, error, get_db, page, require_org, runner_auth
from .models import (AuditEvent, BillingEvent, FindingRecord, Membership, Notification, OneTimeToken, Organization,
                     PolicyException, Project, Runner, SharedReport, TestRun, User, UserSession)
from .notify import notify
from .security import new_token, token_hash

router = APIRouter(prefix="/api/v1", tags=["workspace"])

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


def scrub_paths(node):
    """Remove directory parts of absolute paths from diagnostic text, recursively, in place."""
    if isinstance(node, dict):
        for k, v in node.items():
            if isinstance(v, str) and k in ("traceback", "message", "error", "stderr"):
                node[k] = _PATH.sub(lambda m: PurePath(m.group(0).replace("\\", "/")).name or "<path>", v)
            elif k not in ("body", "reduced"):
                scrub_paths(v)
    elif isinstance(node, list):
        for v in node:
            scrub_paths(v)



# ------------------------------------------------------------------ notifications

@router.get("/notifications")
def notifications(unread: bool = False, limit: int = 30, user: User = Depends(current_user), db: Session = Depends(get_db)):
    limit, _ = page(limit, 0)
    q = select(Notification, Organization.slug).join(Organization, Organization.id == Notification.org_id) \
        .where(Notification.user_id == user.id)
    if unread:
        q = q.where(Notification.read_at.is_(None))
    rows = db.execute(q.order_by(Notification.created_at.desc()).limit(limit)).all()
    unread_count = len(db.scalars(select(Notification.id).where(Notification.user_id == user.id,
                                                                Notification.read_at.is_(None)).limit(100)).all())
    return {"unread": unread_count, "items": [
        {"id": n.id, "org": slug, "kind": n.kind, "title": n.title, "link": n.link, "created_at": n.created_at,
         "read": n.read_at is not None} for n, slug in rows]}


@router.post("/notifications/read", status_code=204)
def mark_read(user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
               .values(read_at=utcnow()))
    db.commit()


# ------------------------------------------------------------------ shared reports

class ShareIn(BaseModel):
    days: int = Field(default=7, ge=1, le=90)


def _strip_local_paths(results: dict) -> dict:
    """Shared views never reveal file paths from the runner (they often contain user names)."""
    r = json.loads(json.dumps(results))
    for k in ("config", "reproduce", "artifacts"):
        r.pop(k, None)
    for c in r.get("contracts", {}).values():
        c["path"] = PurePath(c.get("path", "")).name or c.get("path", "")
    for e in r.get("environments", []):
        e.pop("path", None)
        e.pop("python", None)
        e["source"] = "pypi" if e.get("source_kind") == "pypi" else PurePath(e.get("source", "")).name
        e["freeze"] = clean_freeze(e.get("freeze", []))
    for f in r.get("findings", []):
        f["regression_test"] = PurePath(f.get("regression_test") or "").name
    scrub_paths(r)  # also covers runs uploaded by older CLIs
    return r


@router.post("/organizations/{org_slug}/runs/{run_id}/shares", status_code=201)
def create_share(org_slug: str, run_id: str, body: ShareIn, request: Request, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "write")
    plans.require(db, request.app.state.settings, org, "shared_reports")
    run = db.scalar(select(TestRun).where(TestRun.org_id == org.id, TestRun.id == run_id))
    if run is None:
        raise error(404, "not_found", "Run not found.")
    token = new_token("cvp_")
    share = SharedReport(org_id=org.id, test_run_id=run.id, token_hash=token_hash(token), token_prefix=token[:12],
                         created_by=user.id, expires_at=utcnow() + timedelta(days=body.days))
    db.add(share)
    audit(db, request, "report.shared", org_id=org.id, user=user, target=run.run_id, days=body.days)
    db.commit()
    return {"id": share.id, "expires_at": share.expires_at, "url": f"{request.app.state.settings.public_url}/r/{token}"}


@router.get("/organizations/{org_slug}/runs/{run_id}/shares")
def list_shares(org_slug: str, run_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug)
    rows = db.scalars(select(SharedReport).where(SharedReport.org_id == org.id, SharedReport.test_run_id == run_id)
                      .order_by(SharedReport.created_at.desc())).all()
    now = utcnow()
    return {"items": [{"id": s.id, "token_prefix": s.token_prefix, "created_at": s.created_at, "expires_at": s.expires_at,
                       "views": s.views, "active": s.revoked_at is None and s.expires_at > now} for s in rows]}


@router.delete("/organizations/{org_slug}/shares/{share_id}", status_code=204)
def revoke_share(org_slug: str, share_id: str, request: Request, user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "write")
    s = db.scalar(select(SharedReport).where(SharedReport.org_id == org.id, SharedReport.id == share_id))
    if s is None:
        raise error(404, "not_found", "Shared link not found.")
    s.revoked_at = s.revoked_at or utcnow()
    audit(db, request, "report.share_revoked", org_id=org.id, user=user, target=s.token_prefix)
    db.commit()


@router.get("/shared/{token}")
def view_share(token: str, db: Session = Depends(get_db)):
    s = db.scalar(select(SharedReport).where(SharedReport.token_hash == token_hash(token)))
    if s is None or s.revoked_at is not None or s.expires_at < utcnow():
        raise error(404, "not_found", "This report link is invalid, revoked or expired.")
    s.views += 1
    db.commit()
    run, org = db.get(TestRun, s.test_run_id), db.get(Organization, s.org_id)
    project = db.get(Project, run.project_id)
    res = _strip_local_paths({k: v for k, v in run.results.items() if k != "cases"})
    body = {"organization": org.name, "project": project.name, "release": run.release, "decision": run.decision,
            "uploaded_at": run.created_at, "expires_at": s.expires_at, "results": res}
    return JSONResponse(json.loads(json.dumps(body, default=str)), headers={"X-Robots-Tag": "noindex, nofollow"})


# ------------------------------------------------------------------ policy exceptions

class ExceptionIn(BaseModel):
    project: str = Field(max_length=64)
    finding_id: str = Field(pattern=r"^CV-[0-9A-F]{8}$")
    sdk_version: str | None = Field(default=None, max_length=100)
    reason: str = Field(min_length=10, max_length=2000)
    owner_email: str | None = Field(default=None, max_length=320)
    expires_on: date

MAX_EXCEPTION_DAYS = 180


def _exception_dict(e: PolicyException, project: str, emails: dict[str, str]) -> dict:
    today = utcnow().date()
    status = ("revoked" if e.revoked_at else "pending" if not e.approved_at
              else "expired" if e.expires_on < today else "active")
    return {"id": e.id, "project": project, "finding_id": e.finding_id, "sdk_version": e.sdk_version,
            "reason": e.reason, "owner": emails.get(e.owner_id), "created_by": emails.get(e.created_by),
            "approved_by": emails.get(e.approved_by), "approved_at": e.approved_at, "created_at": e.created_at,
            "expires_on": e.expires_on.isoformat(), "status": status}


def _emails(db, ids) -> dict:
    ids = {i for i in ids if i}
    return dict(db.execute(select(User.id, User.email).where(User.id.in_(ids))).all()) if ids else {}


@router.get("/organizations/{org_slug}/exceptions")
def list_exceptions(org_slug: str, project: str | None = None, finding: str | None = None,
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug)
    q = select(PolicyException, Project.slug).join(Project, Project.id == PolicyException.project_id) \
        .where(PolicyException.org_id == org.id)
    if project:
        q = q.where(Project.slug == project)
    if finding:
        q = q.where(PolicyException.finding_id == finding)
    rows = db.execute(q.order_by(PolicyException.created_at.desc())).all()
    emails = _emails(db, [x for e, _ in rows for x in (e.owner_id, e.created_by, e.approved_by)])
    return {"items": [_exception_dict(e, slug, emails) for e, slug in rows]}


@router.post("/organizations/{org_slug}/exceptions", status_code=201)
def create_exception(org_slug: str, body: ExceptionIn, request: Request, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "write")
    project = db.scalar(select(Project).where(Project.org_id == org.id, Project.slug == body.project))
    if project is None:
        raise error(404, "not_found", "Project not found.")
    today = utcnow().date()
    if not today < body.expires_on <= today + timedelta(days=MAX_EXCEPTION_DAYS):
        raise error(422, "invalid_expiry", f"Expiry must be after today and within {MAX_EXCEPTION_DAYS} days.")
    owner = user
    if body.owner_email:
        owner = db.scalar(select(User).join(Membership, Membership.user_id == User.id)
                          .where(Membership.org_id == org.id, User.email == body.owner_email.strip().lower()))
        if owner is None:
            raise error(422, "invalid_owner", "The owner must be a member of this organization.")
    e = PolicyException(org_id=org.id, project_id=project.id, finding_id=body.finding_id, sdk_version=body.sdk_version,
                        reason=body.reason.strip(), owner_id=owner.id, created_by=user.id, expires_on=body.expires_on)
    db.add(e)
    db.flush()
    audit(db, request, "exception.requested", org_id=org.id, user=user, target=body.finding_id, project=project.slug,
          expires_on=body.expires_on.isoformat())
    notify(db, request, org.id, "exception_requested", f"Exception requested for {body.finding_id} in {project.name}",
           f"/app/{org.slug}/exceptions", roles=PERMISSIONS["manage"], exclude_user=user.id)
    db.commit()
    return _exception_dict(e, project.slug, _emails(db, [e.owner_id, e.created_by]))


def _get_exception(db, org, exc_id) -> PolicyException:
    e = db.scalar(select(PolicyException).where(PolicyException.org_id == org.id, PolicyException.id == exc_id))
    if e is None:
        raise error(404, "not_found", "Exception not found.")
    return e


@router.post("/organizations/{org_slug}/exceptions/{exc_id}/approve")
def approve_exception(org_slug: str, exc_id: str, request: Request, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "manage")
    e = _get_exception(db, org, exc_id)
    if e.revoked_at or e.approved_at:
        raise error(409, "not_pending", "Only pending exceptions can be approved.")
    if e.created_by == user.id:
        raise error(403, "self_approval", "Someone other than the requester must approve an exception.")
    e.approved_by, e.approved_at = user.id, utcnow()
    audit(db, request, "exception.approved", org_id=org.id, user=user, target=e.finding_id)
    db.commit()
    return {"status": "active"}


@router.post("/organizations/{org_slug}/exceptions/{exc_id}/revoke")
def revoke_exception(org_slug: str, exc_id: str, request: Request, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    org, m = require_org(db, user, org_slug, "write")
    e = _get_exception(db, org, exc_id)
    if m.role not in PERMISSIONS["manage"] and e.created_by != user.id:
        raise error(403, "forbidden", "Only the requester or an admin can revoke this exception.")
    e.revoked_at = e.revoked_at or utcnow()
    audit(db, request, "exception.revoked", org_id=org.id, user=user, target=e.finding_id)
    db.commit()
    return {"status": "revoked"}


@router.get("/runner/exceptions")
def runner_exceptions(project: str, runner: Runner = Depends(runner_auth), db: Session = Depends(get_db)):
    """Approved, unrevoked exceptions in the engine's policy format. The engine itself applies expiry."""
    p = db.scalar(select(Project).where(Project.org_id == runner.org_id, Project.slug == project))
    if p is None or (runner.project_id and runner.project_id != p.id):
        raise error(404, "not_found", "Project not found for this runner.")
    rows = db.scalars(select(PolicyException).where(PolicyException.project_id == p.id,
                                                    PolicyException.approved_at.is_not(None),
                                                    PolicyException.revoked_at.is_(None))).all()
    emails = _emails(db, [x for e in rows for x in (e.owner_id, e.approved_by)])
    out = []
    for e in rows:
        x = {"finding": e.finding_id, "reason": e.reason, "owner": emails.get(e.owner_id, "unknown"),
             "created": e.created_at.date().isoformat(), "expires": e.expires_on.isoformat(),
             "approved_by": [emails.get(e.approved_by, "unknown")]}
        if e.sdk_version:
            x["sdk_version"] = e.sdk_version
        out.append(x)
    return {"project": p.slug, "exceptions": out}


# ------------------------------------------------------------------ usage & billing

@router.get("/organizations/{org_slug}/usage")
def get_usage(org_slug: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug)
    settings = request.app.state.settings
    return {"plan": org.plan, "subscription_status": org.subscription_status, "billing_mode": settings.billing_mode,
            "entitlements": plans.entitlements(org), "usage": plans.usage(db, org),
            "retention_days": plans.effective_retention_days(settings, org),
            "plans": plans.PLANS}


def _verify_signature(secret: str, header: str, body: bytes, tolerance: int = 300) -> bool:
    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        ts = int(parts["t"])
    except (ValueError, KeyError):
        return False
    if abs(time.time() - ts) > tolerance:  # replay protection
        return False
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, parts.get("v1", ""))


@router.post("/billing/webhook")
async def billing_webhook(request: Request, db: Session = Depends(get_db)):
    """Provider-neutral webhook. A provider adapter (not included) translates its events into this shape:
    {"id": "...", "type": "subscription.updated" | "subscription.canceled", "data": {"organization": slug,
    "plan": "team", "status": "active"}}, signed as Codevow-Signature: t=<unix>,v1=<hex hmac-sha256>."""
    secret = request.app.state.settings.billing_webhook_secret
    if not secret:
        raise error(404, "not_found", "Billing is not enabled on this server.")
    body = await request.body()
    if len(body) > 64 * 1024 or not _verify_signature(secret, request.headers.get("codevow-signature", ""), body):
        raise error(400, "invalid_signature", "Webhook signature is missing, invalid or too old.")
    try:
        event = json.loads(body)
        event_id, kind, data = str(event["id"])[:200], str(event["type"])[:100], event.get("data") or {}
    except (ValueError, KeyError, TypeError):
        raise error(400, "invalid_event", "Webhook body is not a valid event.")
    if db.get(BillingEvent, event_id):
        return {"status": "duplicate"}
    org = db.scalar(select(Organization).where(Organization.slug == str(data.get("organization", ""))))
    outcome = "ignored"
    if org is not None and kind == "subscription.updated" and data.get("plan") in plans.PLANS:
        org.plan, org.subscription_status = data["plan"], str(data.get("status", "active"))[:20]
        outcome = f"plan={org.plan} status={org.subscription_status}"
    elif org is not None and kind == "subscription.canceled":
        org.plan, org.subscription_status = "free", "canceled"
        outcome = "plan=free status=canceled"
    db.add(BillingEvent(id=event_id, org_id=org.id if org else None, type=kind, payload=event, outcome=outcome))
    if org is not None and outcome != "ignored":
        audit(db, request, "billing.subscription_changed", org_id=org.id, target=org.slug, outcome=outcome)
    db.commit()
    return {"status": "processed", "outcome": outcome}


# ------------------------------------------------------------------ privacy & data lifecycle

class OrgSettingsIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    retention_days: int | None = Field(default=None, ge=7, le=3650)
    clear_retention: bool = False


class ConfirmIn(BaseModel):
    confirm: str = Field(max_length=64)


@router.patch("/organizations/{org_slug}")
def update_org(org_slug: str, body: OrgSettingsIn, request: Request, user: User = Depends(current_user),
               db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "manage")
    if body.name is not None:
        org.name = body.name.strip()
    if body.clear_retention:
        org.retention_days = None
    elif body.retention_days is not None:
        org.retention_days = body.retention_days
    audit(db, request, "organization.updated", org_id=org.id, user=user, target=org.slug,
          retention_days=org.retention_days)
    db.commit()
    return {"slug": org.slug, "name": org.name, "retention_days": org.retention_days,
            "effective_retention_days": plans.effective_retention_days(request.app.state.settings, org)}


@router.get("/organizations/{org_slug}/export")
def export_org(org_slug: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "owner")
    projects = {p.id: p.slug for p in db.scalars(select(Project).where(Project.org_id == org.id))}
    members = db.execute(select(User.email, User.name, Membership.role).join(Membership, Membership.user_id == User.id)
                         .where(Membership.org_id == org.id)).all()
    runs = db.scalars(select(TestRun).where(TestRun.org_id == org.id).order_by(TestRun.created_at)).all()
    events = db.scalars(select(AuditEvent).where(AuditEvent.org_id == org.id).order_by(AuditEvent.created_at)).all()
    audit(db, request, "organization.exported", org_id=org.id, user=user, target=org.slug)
    db.commit()
    data = {
        "format": "codevow-org-export/1", "exported_at": utcnow(), "organization": {"slug": org.slug, "name": org.name,
                                                                                     "plan": org.plan},
        "members": [{"email": e, "name": n, "role": r} for e, n, r in members],
        "projects": sorted(projects.values()),
        "runs": [{"project": projects[r.project_id], "run_id": r.run_id, "release": r.release, "commit": r.commit,
                  "decision": r.decision, "uploaded_at": r.created_at, "results": r.results} for r in runs],
        "exceptions": list_exceptions(org_slug, user=user, db=db)["items"],
        "audit_events": [{"action": e.action, "target": e.target, "details": e.details, "at": e.created_at}
                         for e in events],
    }
    return JSONResponse(json.loads(json.dumps(data, default=str)),
                        headers={"Content-Disposition": f'attachment; filename="codevow-{org.slug}-export.json"'})


@router.delete("/organizations/{org_slug}", status_code=204)
def delete_org(org_slug: str, body: ConfirmIn, request: Request, user: User = Depends(current_user),
               db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "owner")
    if body.confirm != org.slug:
        raise error(422, "confirmation_mismatch", f"Type the organization slug ({org.slug}) to confirm.")
    audit(db, request, "organization.deleted", user=user, target=org.slug)  # kept: org_id is not set
    db.delete(org)
    db.commit()


@router.delete("/organizations/{org_slug}/projects/{project_slug}", status_code=204)
def delete_project(org_slug: str, project_slug: str, body: ConfirmIn, request: Request,
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "manage")
    p = db.scalar(select(Project).where(Project.org_id == org.id, Project.slug == project_slug))
    if p is None:
        raise error(404, "not_found", "Project not found.")
    if body.confirm != p.slug:
        raise error(422, "confirmation_mismatch", f"Type the project slug ({p.slug}) to confirm.")
    db.delete(p)
    audit(db, request, "project.deleted", org_id=org.id, user=user, target=project_slug)
    db.commit()


@router.delete("/organizations/{org_slug}/runs/{run_id}", status_code=204)
def delete_run(org_slug: str, run_id: str, request: Request, user: User = Depends(current_user),
               db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "manage")
    r = db.scalar(select(TestRun).where(TestRun.org_id == org.id, TestRun.id == run_id))
    if r is None:
        raise error(404, "not_found", "Run not found.")
    db.delete(r)
    audit(db, request, "run.deleted", org_id=org.id, user=user, target=r.run_id)
    db.commit()


def purge(db: Session, settings, now=None) -> dict:
    """Delete data past its retention period. Run daily (`codevow-api purge`)."""
    now = now or utcnow()
    counts = {"runs": 0, "tokens": 0, "sessions": 0, "notifications": 0}
    for org in db.scalars(select(Organization)).all():
        days = plans.effective_retention_days(settings, org)
        if days:
            old = db.scalars(select(TestRun.id).where(TestRun.org_id == org.id,
                                                      TestRun.created_at < now - timedelta(days=days))).all()
            if old:
                db.execute(delete(FindingRecord).where(FindingRecord.test_run_id.in_(old)))
                db.execute(delete(SharedReport).where(SharedReport.test_run_id.in_(old)))
                counts["runs"] += db.execute(delete(TestRun).where(TestRun.id.in_(old))).rowcount
    counts["tokens"] = db.execute(delete(OneTimeToken).where(OneTimeToken.expires_at < now - timedelta(days=30))).rowcount
    counts["sessions"] = db.execute(delete(UserSession).where(UserSession.expires_at < now - timedelta(days=30))).rowcount
    counts["notifications"] = db.execute(delete(Notification).where(
        Notification.created_at < now - timedelta(days=180))).rowcount
    db.commit()
    return counts
