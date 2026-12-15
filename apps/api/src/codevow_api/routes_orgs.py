from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import utcnow
from . import plans
from .deps import audit, current_user, error, get_db, page, require_org
from .models import ROLES, AuditEvent, Membership, Organization, Project, Runner, User
from .security import new_token, token_hash

router = APIRouter(prefix="/api/v1/organizations", tags=["organizations"])
SLUG = r"^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$"


class OrgIn(BaseModel):
    slug: str = Field(pattern=SLUG)
    name: str = Field(min_length=1, max_length=200)


class MemberIn(BaseModel):
    email: str = Field(max_length=320)
    role: str = Field(pattern="^(" + "|".join(ROLES) + ")$")


class RoleIn(BaseModel):
    role: str = Field(pattern="^(" + "|".join(ROLES) + ")$")


class ProjectIn(BaseModel):
    slug: str = Field(pattern=SLUG)
    name: str = Field(min_length=1, max_length=200)


class RunnerIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    project: str | None = Field(default=None, pattern=SLUG)


@router.get("")
def list_orgs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(Organization, Membership.role).join(Membership, Membership.org_id == Organization.id)
                      .where(Membership.user_id == user.id).order_by(Organization.name)).all()
    return {"items": [{"slug": o.slug, "name": o.name, "role": r} for o, r in rows]}


@router.post("", status_code=201)
def create_org(body: OrgIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if db.scalar(select(Organization).where(Organization.slug == body.slug)):
        raise error(409, "slug_taken", "That organization URL is taken. Choose another.")
    org = Organization(slug=body.slug, name=body.name.strip())
    db.add(org)
    db.flush()
    db.add(Membership(org_id=org.id, user_id=user.id, role="owner"))
    audit(db, request, "organization.created", org_id=org.id, user=user, target=org.slug)
    db.commit()
    return {"slug": org.slug, "name": org.name, "role": "owner"}


@router.get("/{org_slug}")
def get_org(org_slug: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, m = require_org(db, user, org_slug)
    return {"slug": org.slug, "name": org.name, "role": m.role, "created_at": org.created_at}


# ------------------------------------------------------------------ members

@router.get("/{org_slug}/members")
def list_members(org_slug: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug)
    rows = db.execute(select(Membership, User).join(User, User.id == Membership.user_id)
                      .where(Membership.org_id == org.id).order_by(User.email)).all()
    return {"items": [{"user_id": u.id, "email": u.email, "name": u.name, "role": m.role, "since": m.created_at}
                      for m, u in rows]}


def _check_role_change(actor: Membership, target_role_before: str | None, target_role_after: str | None):
    touches_owner = "owner" in (target_role_before, target_role_after)
    if touches_owner and actor.role != "owner":
        raise error(403, "forbidden", "Only owners can grant, change or remove the owner role.")


def _owners(db: Session, org_id: str) -> int:
    return db.scalar(select(func.count()).select_from(Membership)
                     .where(Membership.org_id == org_id, Membership.role == "owner"))


@router.post("/{org_slug}/members", status_code=201)
def add_member(org_slug: str, body: MemberIn, request: Request, user: User = Depends(current_user),
               db: Session = Depends(get_db)):
    org, me = require_org(db, user, org_slug, "manage")
    _check_role_change(me, None, body.role)
    target = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if target is None:
        raise error(404, "user_not_found", "No Codevow account uses that email. Send an invitation instead.")
    if db.scalar(select(Membership).where(Membership.org_id == org.id, Membership.user_id == target.id)):
        raise error(409, "already_member", "That person is already a member.")
    plans.require(db, request.app.state.settings, org, "members")
    db.add(Membership(org_id=org.id, user_id=target.id, role=body.role))
    audit(db, request, "member.added", org_id=org.id, user=user, target=target.email, role=body.role)
    db.commit()
    return {"user_id": target.id, "email": target.email, "name": target.name, "role": body.role}


@router.patch("/{org_slug}/members/{user_id}")
def change_role(org_slug: str, user_id: str, body: RoleIn, request: Request, user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    org, me = require_org(db, user, org_slug, "manage")
    m = db.scalar(select(Membership).where(Membership.org_id == org.id, Membership.user_id == user_id))
    if m is None:
        raise error(404, "not_found", "Member not found.")
    _check_role_change(me, m.role, body.role)
    if m.role == "owner" and body.role != "owner" and _owners(db, org.id) == 1:
        raise error(409, "last_owner", "An organization needs at least one owner.")
    before, m.role = m.role, body.role
    audit(db, request, "member.role_changed", org_id=org.id, user=user, target=user_id, before=before, after=body.role)
    db.commit()
    return {"user_id": user_id, "role": m.role}


@router.delete("/{org_slug}/members/{user_id}", status_code=204)
def remove_member(org_slug: str, user_id: str, request: Request, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    org, me = require_org(db, user, org_slug, "read" if user_id == user.id else "manage")  # anyone may leave
    m = db.scalar(select(Membership).where(Membership.org_id == org.id, Membership.user_id == user_id))
    if m is None:
        raise error(404, "not_found", "Member not found.")
    if user_id != user.id:
        _check_role_change(me, m.role, None)
    if m.role == "owner" and _owners(db, org.id) == 1:
        raise error(409, "last_owner", "An organization needs at least one owner.")
    db.delete(m)
    audit(db, request, "member.removed", org_id=org.id, user=user, target=user_id)
    db.commit()


# ------------------------------------------------------------------ projects

def project_dict(p: Project) -> dict:
    return {"id": p.id, "slug": p.slug, "name": p.name, "created_at": p.created_at}


@router.get("/{org_slug}/projects")
def list_projects(org_slug: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug)
    return {"items": [project_dict(p) for p in db.scalars(select(Project).where(Project.org_id == org.id)
                                                            .order_by(Project.name))]}


@router.post("/{org_slug}/projects", status_code=201)
def create_project(org_slug: str, body: ProjectIn, request: Request, user: User = Depends(current_user),
                   db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "write")
    plans.require(db, request.app.state.settings, org, "projects")
    if db.scalar(select(Project).where(Project.org_id == org.id, Project.slug == body.slug)):
        raise error(409, "slug_taken", "A project with that slug already exists.")
    p = Project(org_id=org.id, slug=body.slug, name=body.name.strip())
    db.add(p)
    audit(db, request, "project.created", org_id=org.id, user=user, target=body.slug)
    db.commit()
    return project_dict(p)


# ------------------------------------------------------------------ runners

def runner_dict(r: Runner, project_slug: str | None) -> dict:
    return {"id": r.id, "name": r.name, "project": project_slug, "token_prefix": r.token_prefix,
            "created_at": r.created_at, "last_seen_at": r.last_seen_at, "revoked_at": r.revoked_at,
            "status": "revoked" if r.revoked_at else ("idle" if r.last_seen_at else "never connected")}


@router.get("/{org_slug}/runners")
def list_runners(org_slug: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug)
    rows = db.execute(select(Runner, Project.slug).outerjoin(Project, Project.id == Runner.project_id)
                      .where(Runner.org_id == org.id).order_by(Runner.created_at.desc())).all()
    return {"items": [runner_dict(r, s) for r, s in rows]}


@router.post("/{org_slug}/runners", status_code=201)
def create_runner(org_slug: str, body: RunnerIn, request: Request, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "manage")
    plans.require(db, request.app.state.settings, org, "runners")
    project_id = None
    if body.project:
        project = db.scalar(select(Project).where(Project.org_id == org.id, Project.slug == body.project))
        if project is None:
            raise error(404, "not_found", "Project not found.")
        project_id = project.id
    token = new_token("cvr_")
    r = Runner(org_id=org.id, project_id=project_id, name=body.name.strip(), token_prefix=token[:12],
               token_hash=token_hash(token), created_by=user.id)
    db.add(r)
    audit(db, request, "runner.created", org_id=org.id, user=user, target=body.name, project=body.project)
    db.commit()
    return runner_dict(r, body.project) | {"token": token}  # shown once, never stored in clear


@router.delete("/{org_slug}/runners/{runner_id}", status_code=204)
def revoke_runner(org_slug: str, runner_id: str, request: Request, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "manage")
    r = db.scalar(select(Runner).where(Runner.org_id == org.id, Runner.id == runner_id))
    if r is None:
        raise error(404, "not_found", "Runner not found.")
    if r.revoked_at is None:
        r.revoked_at = utcnow()
        audit(db, request, "runner.revoked", org_id=org.id, user=user, target=r.name)
        db.commit()


# ------------------------------------------------------------------ audit log

@router.get("/{org_slug}/audit-logs")
def audit_logs(org_slug: str, limit: int = 50, offset: int = 0, user: User = Depends(current_user),
               db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "manage")
    limit, offset = page(limit, offset)
    q = select(AuditEvent, User.email).outerjoin(User, User.id == AuditEvent.actor_user_id) \
        .where(AuditEvent.org_id == org.id)
    total = db.scalar(select(func.count()).select_from(q.subquery()))
    rows = db.execute(q.order_by(AuditEvent.created_at.desc()).limit(limit).offset(offset)).all()
    return {"total": total, "limit": limit, "offset": offset, "items": [
        {"id": e.id, "action": e.action, "target": e.target, "actor": email or (f"runner {e.actor_runner_id}"
                                                                                 if e.actor_runner_id else None),
         "details": e.details, "ip": e.ip, "created_at": e.created_at} for e, email in rows]}
