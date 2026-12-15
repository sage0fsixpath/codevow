"""Plan entitlements and usage. Prices are hypotheses (see docs); limits apply only in billing_mode=enforce."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .deps import error
from .models import Membership, OneTimeToken, Organization, Project, Runner, TestRun

UNLIMITED = None
PLANS: dict[str, dict] = {
    "free": {"label": "Free", "price": "$0", "projects": 1, "members": 3, "runners": 1, "runs_per_month": 50,
             "retention_days": 14, "shared_reports": False},
    "team": {"label": "Team", "price": "$99/month (proposed)", "projects": 10, "members": 25, "runners": 10,
             "runs_per_month": 2000, "retention_days": 365, "shared_reports": True},
    "scale": {"label": "Scale", "price": "$399/month (proposed)", "projects": 50, "members": 100, "runners": 50,
              "runs_per_month": 20000, "retention_days": 730, "shared_reports": True},
    "enterprise": {"label": "Enterprise", "price": "custom", "projects": UNLIMITED, "members": UNLIMITED,
                   "runners": UNLIMITED, "runs_per_month": UNLIMITED, "retention_days": UNLIMITED, "shared_reports": True},
}


def month_start(now: datetime | None = None) -> datetime:
    now = now or datetime.now(timezone.utc)
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def usage(db: Session, org: Organization) -> dict:
    count = lambda model, *where: db.scalar(select(func.count()).select_from(model).where(*where))  # noqa: E731
    month = db.execute(select(func.count(), func.coalesce(func.sum(TestRun.size_bytes), 0))
                       .where(TestRun.org_id == org.id, TestRun.created_at >= month_start())).one()
    runs_month = db.scalars(select(TestRun.summary).where(TestRun.org_id == org.id,
                                                          TestRun.created_at >= month_start())).all()
    return {
        "projects": count(Project, Project.org_id == org.id),
        "members": count(Membership, Membership.org_id == org.id)
        + count(OneTimeToken, OneTimeToken.org_id == org.id, OneTimeToken.purpose == "invite",
                OneTimeToken.used_at.is_(None), OneTimeToken.expires_at > datetime.now(timezone.utc)),
        "runners": count(Runner, Runner.org_id == org.id, Runner.revoked_at.is_(None)),
        "runs_per_month": month[0],
        "executions_this_month": sum(s.get("executions", 0) for s in runs_month),
        "stored_bytes": db.scalar(select(func.coalesce(func.sum(TestRun.size_bytes), 0)).where(TestRun.org_id == org.id)),
        "uploaded_bytes_this_month": month[1],
    }


def entitlements(org: Organization) -> dict:
    return PLANS.get(org.plan, PLANS["free"])


def require(db: Session, settings, org: Organization, resource: str) -> None:
    """Raise 402 if adding one more `resource` would exceed the plan. No-op when billing is off."""
    if settings.billing_mode != "enforce":
        return
    limit = entitlements(org)[resource]
    if limit is True or limit is UNLIMITED:
        return
    if limit is False:
        raise error(402, "plan_limit", f"The {entitlements(org)['label']} plan does not include this feature.")
    if usage(db, org)[resource] >= limit:
        raise error(402, "plan_limit", f"The {entitlements(org)['label']} plan allows {limit} {resource.replace('_', ' ')}. "
                                       "Upgrade the plan or remove something first.")


def effective_retention_days(settings, org: Organization) -> int | None:
    plan_days = entitlements(org)["retention_days"] if settings.billing_mode == "enforce" else UNLIMITED
    days = [d for d in (org.retention_days, plan_days) if d is not None]
    return min(days) if days else None
