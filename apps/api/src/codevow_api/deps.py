"""Shared request plumbing: settings, DB session, authentication, CSRF, authorization, audit."""
from __future__ import annotations

import hmac
import os
from dataclasses import dataclass, field
from datetime import timedelta

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import utcnow
from .models import AuditEvent, Membership, Organization, Runner, SSOConnection, User, UserSession
from .security import token_hash

SESSION_COOKIE = "codevow_session"
UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}

# Permission -> roles allowed. Enforced on the server for every organization-scoped request.
PERMISSIONS = {
    "read": {"owner", "admin", "developer", "reviewer", "billing", "viewer"},
    "write": {"owner", "admin", "developer"},
    "manage": {"owner", "admin"},
    "owner": {"owner"},
}


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: os.environ.get("CODEVOW_DATABASE_URL", "sqlite:///./codevow-dev.db"))
    cookie_secure: bool = field(default_factory=lambda: os.environ.get("CODEVOW_COOKIE_SECURE", "false") == "true")
    # Origins allowed to make cookie-authenticated state-changing requests (the web app).
    allowed_origins: list[str] = field(default_factory=lambda: os.environ.get(
        "CODEVOW_ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000").split(","))
    session_days: int = 14
    max_upload_bytes: int = 10 * 2**20
    # Base URL of the web app, used in links inside emails.
    public_url: str = field(default_factory=lambda: os.environ.get("CODEVOW_PUBLIC_URL", "http://localhost:3000").rstrip("/"))
    # off: self-hosted, no plan limits. enforce: hosted service applies plan entitlements.
    billing_mode: str = field(default_factory=lambda: os.environ.get("CODEVOW_BILLING_MODE", "off"))
    billing_webhook_secret: str = field(default_factory=lambda: os.environ.get("CODEVOW_BILLING_WEBHOOK_SECRET", ""))
    # Encrypts identity provider client secrets (Fernet key). Required to configure single sign-on.
    secret_key: str = field(default_factory=lambda: os.environ.get("CODEVOW_SECRET_KEY", ""))
    # Development and tests only: allow http and private addresses for identity providers.
    allow_insecure_idp: bool = field(default_factory=lambda: os.environ.get("CODEVOW_ALLOW_INSECURE_IDP", "false") == "true")
    # /api/v1/metrics is disabled unless a token is set.
    metrics_token: str = field(default_factory=lambda: os.environ.get("CODEVOW_METRICS_TOKEN", ""))


def error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status, detail={"code": code, "message": message})


def get_db(request: Request):
    db = request.app.state.sessionmaker()
    try:
        yield db
    finally:
        db.close()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def current_auth(request: Request, db: Session = Depends(get_db)) -> tuple[UserSession, User]:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise error(401, "unauthenticated", "Sign in to continue.")
    row = db.execute(select(UserSession, User).join(User, User.id == UserSession.user_id)
                     .where(UserSession.token_hash == token_hash(token))).first()
    now = utcnow()
    if row is None or row[0].revoked_at is not None or row[0].expires_at < now:
        raise error(401, "unauthenticated", "Your session has expired. Sign in again.")
    sess, user = row
    if request.method in UNSAFE:
        origin = request.headers.get("origin")
        if origin and origin not in request.app.state.settings.allowed_origins:
            raise error(403, "origin_rejected", "Request origin is not allowed.")
        sent = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(sent, sess.csrf_token):
            raise error(403, "csrf_failed", "Missing or invalid CSRF token. Reload the page and try again.")
    if now - sess.last_seen_at > timedelta(minutes=5):
        sess.last_seen_at = now
        db.commit()
    user.session_sso_connection_id = sess.sso_connection_id  # transient: read by require_org
    return sess, user


def current_user(auth=Depends(current_auth)) -> User:
    return auth[1]


def require_org(db: Session, user: User, slug: str, permission: str = "read") -> tuple[Organization, Membership]:
    row = db.execute(select(Organization, Membership).join(Membership, Membership.org_id == Organization.id)
                     .where(Organization.slug == slug, Membership.user_id == user.id)).first()
    if row is None:  # same answer for "does not exist" and "not a member": no tenant enumeration
        raise error(404, "not_found", "Organization not found.")
    if row[1].role not in PERMISSIONS[permission]:
        raise error(403, "forbidden", f"Your role ({row[1].role}) cannot do this.")
    conn = db.scalar(select(SSOConnection).where(SSOConnection.org_id == row[0].id, SSOConnection.sso_required.is_(True)))
    # Owners keep password access as a break-glass route if the identity provider is down or misconfigured.
    if conn is not None and row[1].role != "owner" and getattr(user, "session_sso_connection_id", None) != conn.id:
        raise error(403, "sso_required", "This organization requires single sign-on. Sign in with SSO to continue.")
    return row[0], row[1]


def runner_auth(request: Request, db: Session = Depends(get_db)) -> Runner:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        raise error(401, "unauthenticated", "Runner token required (Authorization: Bearer cvr_...).")
    runner = db.scalar(select(Runner).where(Runner.token_hash == token_hash(header[7:].strip())))
    if runner is None or runner.revoked_at is not None:
        raise error(401, "unauthenticated", "Runner token is invalid or revoked.")
    return runner


def audit(db: Session, request: Request, action: str, *, org_id=None, user=None, runner=None, target="", **details):
    db.add(AuditEvent(org_id=org_id, actor_user_id=user.id if user else None,
                      actor_runner_id=runner.id if runner else None, action=action, target=target,
                      details=details, ip=client_ip(request)))


def page(limit: int = 50, offset: int = 0) -> tuple[int, int]:
    if not 1 <= limit <= 200 or offset < 0:
        raise error(422, "invalid_pagination", "limit must be 1-200 and offset >= 0")
    return limit, offset
