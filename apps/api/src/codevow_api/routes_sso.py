"""OpenID Connect single sign-on per organization.

Trust rules (see docs/sso.md):
- Users are matched by (connection, subject), never by email.
- An existing account is linked only by its signed-in owner ("link" flow).
- A first SSO sign-in creates an account only for a pending invitation to this organization whose
  email equals the provider's verified email, and only if no account uses that email yet.
"""
from __future__ import annotations

import secrets
from datetime import timedelta
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import oidc
from .db import utcnow
from .deps import audit, current_user, error, get_db, require_org
from .models import Membership, OneTimeToken, Organization, SSOConnection, SSOIdentity, SSOLogin, User
from .routes_auth import _start_session
from .security import token_hash

router = APIRouter(prefix="/api/v1", tags=["sso"])
STATE_COOKIE = "codevow_sso_state"
SSO_ONLY_PASSWORD = "!sso"  # not a valid hash: password sign-in always fails for SSO-only accounts


class ConnectionIn(BaseModel):
    issuer: str = Field(min_length=8, max_length=500)
    client_id: str = Field(min_length=1, max_length=300)
    client_secret: str | None = Field(default=None, min_length=1, max_length=2000)
    sso_required: bool = False


class StartIn(BaseModel):
    org: str = Field(min_length=3, max_length=64)


def _redirect_uri(request: Request) -> str:
    return f"{request.app.state.settings.public_url}/api/v1/auth/sso/callback"


def _conn_dict(c: SSOConnection, request: Request) -> dict:
    return {"issuer": c.issuer, "client_id": c.client_id, "sso_required": c.sso_required, "updated_at": c.updated_at,
            "redirect_uri": _redirect_uri(request)}


# ------------------------------------------------------------------ configuration (owners)

@router.get("/organizations/{org_slug}/sso")
def get_sso(org_slug: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "manage")
    c = db.scalar(select(SSOConnection).where(SSOConnection.org_id == org.id))
    return {"connection": _conn_dict(c, request) if c else None, "redirect_uri": _redirect_uri(request)}


@router.put("/organizations/{org_slug}/sso")
def put_sso(org_slug: str, body: ConnectionIn, request: Request, user: User = Depends(current_user),
            db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "owner")
    settings = request.app.state.settings
    c = db.scalar(select(SSOConnection).where(SSOConnection.org_id == org.id))
    if c is None and not body.client_secret:
        raise error(422, "missing_secret", "A client secret is required for a new connection.")
    try:
        meta = oidc.discover(body.issuer, settings.allow_insecure_idp)
        jwks = oidc.http_json(meta["jwks_uri"], settings.allow_insecure_idp)
        secret_enc = oidc.fernet(settings.secret_key).encrypt(body.client_secret.encode()).decode() \
            if body.client_secret else c.client_secret_enc
    except oidc.OIDCError as e:
        raise error(422, "sso_config", str(e))
    if c is None:
        c = SSOConnection(org_id=org.id, created_by=user.id)
        db.add(c)
    c.issuer, c.client_id, c.client_secret_enc = meta["issuer"].rstrip("/"), body.client_id, secret_enc
    c.authorization_endpoint, c.token_endpoint, c.jwks_uri = meta["authorization_endpoint"], meta["token_endpoint"], meta["jwks_uri"]
    c.jwks, c.sso_required, c.updated_at = jwks, body.sso_required, utcnow()
    audit(db, request, "sso.connection_saved", org_id=org.id, user=user, target=c.issuer, sso_required=c.sso_required)
    db.commit()
    return {"connection": _conn_dict(c, request)}


@router.delete("/organizations/{org_slug}/sso", status_code=204)
def delete_sso(org_slug: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "owner")
    c = db.scalar(select(SSOConnection).where(SSOConnection.org_id == org.id))
    if c is not None:
        db.delete(c)
        audit(db, request, "sso.connection_deleted", org_id=org.id, user=user, target=c.issuer)
        db.commit()


# ------------------------------------------------------------------ sign-in

def _begin(db: Session, request: Request, slug: str, link_user: User | None) -> dict:
    row = db.execute(select(Organization, SSOConnection).join(SSOConnection, SSOConnection.org_id == Organization.id)
                     .where(Organization.slug == slug)).first()
    if row is None:
        raise error(404, "sso_not_configured", "That organization does not use single sign-on here.")
    org, c = row
    p = oidc.new_login()
    db.add(SSOLogin(state_hash=token_hash(p["state"]), nonce=p["nonce"], code_verifier=p["verifier"],
                    connection_id=c.id, link_user_id=link_user.id if link_user else None,
                    expires_at=utcnow() + timedelta(minutes=10)))
    db.commit()
    query = urlencode({"response_type": "code", "client_id": c.client_id, "redirect_uri": _redirect_uri(request),
                       "scope": "openid email profile", "state": p["state"], "nonce": p["nonce"],
                       "code_challenge": p["challenge"], "code_challenge_method": "S256"})
    sep = "&" if "?" in c.authorization_endpoint else "?"
    return {"redirect_url": f"{c.authorization_endpoint}{sep}{query}", "state": p["state"]}


def _with_state_cookie(request: Request, data: dict):
    resp = JSONResponse({"redirect_url": data["redirect_url"]})
    # Binds the sign-in to this browser: the callback must present the same state (login CSRF protection).
    resp.set_cookie(STATE_COOKIE, data["state"], max_age=600, httponly=True, samesite="lax",
                    secure=request.app.state.settings.cookie_secure, path="/api/v1/auth/sso")
    return resp


@router.post("/auth/sso/start")
def sso_start(body: StartIn, request: Request, db: Session = Depends(get_db)):
    return _with_state_cookie(request, _begin(db, request, body.org.strip().lower(), None))


@router.post("/auth/sso/link")
def sso_link(body: StartIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _with_state_cookie(request, _begin(db, request, body.org.strip().lower(), user))


@router.get("/auth/sso/callback")
def sso_callback(request: Request, state: str = "", code: str = "", db: Session = Depends(get_db)):
    settings = request.app.state.settings
    public = settings.public_url
    error_param = request.query_params.get("error", "")
    login = db.scalar(select(SSOLogin).where(SSOLogin.state_hash == token_hash(state))) if state else None
    conn = db.get(SSOConnection, login.connection_id) if login else None
    org = db.get(Organization, conn.org_id) if conn else None

    def fail(reason: str, detail: str = ""):
        audit(db, request, "sso.login_rejected", org_id=org.id if org else None, target=reason, detail=detail[:300])
        db.commit()
        resp = RedirectResponse(f"{public}/signin?sso_error={reason}", status_code=303)
        resp.delete_cookie(STATE_COOKIE, path="/api/v1/auth/sso")
        return resp

    cookie = request.cookies.get(STATE_COOKIE, "")
    if not state or not cookie or not secrets.compare_digest(cookie, state):
        return fail("state", "state cookie missing or different")
    if login is None or login.used_at is not None or login.expires_at < utcnow():
        return fail("expired")
    login.used_at = utcnow()
    db.commit()
    if error_param or not code:
        return fail("provider", error_param or "no code")

    try:
        secret = oidc.decrypt(settings.secret_key, conn.client_secret_enc)
        tok = oidc.http_json(conn.token_endpoint, settings.allow_insecure_idp, auth=(conn.client_id, secret), data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": _redirect_uri(request),
            "code_verifier": login.code_verifier})
        if not isinstance(tok.get("id_token"), str):
            raise oidc.OIDCError("token response has no id_token")
        check = dict(issuer=conn.issuer, client_id=conn.client_id, nonce=login.nonce)
        try:
            claims = oidc.verify_id_token(tok["id_token"], jwks=conn.jwks, **check)
        except oidc.OIDCError as e:
            if "no matching signing key" not in str(e):
                raise
            conn.jwks = oidc.http_json(conn.jwks_uri, settings.allow_insecure_idp)  # provider rotated its keys
            claims = oidc.verify_id_token(tok["id_token"], jwks=conn.jwks, **check)
    except oidc.OIDCError as e:
        return fail("token", str(e))

    subject = str(claims["sub"])[:300]
    email = str(claims.get("email", "")).strip().lower()
    email_verified = claims.get("email_verified") in (True, "true")
    identity = db.scalar(select(SSOIdentity).where(SSOIdentity.connection_id == conn.id, SSOIdentity.subject == subject))
    dest = f"{public}/app/{org.slug}"

    if login.link_user_id:  # signed-in user linking their own account
        user = db.get(User, login.link_user_id)
        if identity is not None and identity.user_id != user.id:
            return fail("link_conflict", "this provider account is linked to another Codevow user")
        if not db.scalar(select(Membership).where(Membership.org_id == org.id, Membership.user_id == user.id)):
            return fail("not_member")
        if identity is None:
            db.add(SSOIdentity(connection_id=conn.id, subject=subject, user_id=user.id, email=email))
            audit(db, request, "sso.linked", org_id=org.id, user=user, target=user.email)
        dest = f"{public}/app/account?sso=linked"
    elif identity is not None:
        user = db.get(User, identity.user_id)
    else:
        if not (email and email_verified):
            return fail("email", "provider did not return a verified email")
        invite = db.scalar(select(OneTimeToken).where(
            OneTimeToken.purpose == "invite", OneTimeToken.org_id == org.id, OneTimeToken.email == email,
            OneTimeToken.used_at.is_(None), OneTimeToken.expires_at > utcnow()))
        if invite is None:
            return fail("not_invited", email)
        if db.scalar(select(User).where(User.email == email)) is not None:
            # Never attach an existing account because a provider asserted its email.
            return fail("account_exists", email)
        user = User(email=email, name=str(claims.get("name") or email.split("@")[0])[:200],
                    password_hash=SSO_ONLY_PASSWORD, email_verified_at=utcnow())
        db.add(user)
        db.flush()
        db.add(Membership(org_id=org.id, user_id=user.id, role=invite.role))
        invite.used_at = utcnow()
        db.add(SSOIdentity(connection_id=conn.id, subject=subject, user_id=user.id, email=email))
        audit(db, request, "member.joined", org_id=org.id, user=user, target=email, role=invite.role, via="sso")

    if not db.scalar(select(Membership).where(Membership.org_id == org.id, Membership.user_id == user.id)):
        return fail("not_member")
    resp = RedirectResponse(dest, status_code=303)
    resp.delete_cookie(STATE_COOKIE, path="/api/v1/auth/sso")
    sess = _start_session(db, request, resp, user)
    sess.sso_connection_id = conn.id
    audit(db, request, "sso.login", org_id=org.id, user=user, target=user.email)
    db.commit()
    return resp


# ------------------------------------------------------------------ linked identities (own account)

@router.get("/auth/sso/identities")
def identities(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.execute(select(SSOIdentity, Organization).join(SSOConnection, SSOConnection.id == SSOIdentity.connection_id)
                      .join(Organization, Organization.id == SSOConnection.org_id)
                      .where(SSOIdentity.user_id == user.id)).all()
    return {"items": [{"id": i.id, "org": o.slug, "org_name": o.name, "email": i.email, "linked_at": i.created_at}
                      for i, o in rows], "has_password": user.password_hash != SSO_ONLY_PASSWORD}


@router.delete("/auth/sso/identities/{identity_id}", status_code=204)
def unlink(identity_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    i = db.scalar(select(SSOIdentity).where(SSOIdentity.id == identity_id, SSOIdentity.user_id == user.id))
    if i is None:
        raise error(404, "not_found", "Linked sign-in not found.")
    db.delete(i)
    audit(db, request, "sso.unlinked", user=user, target=user.email)
    db.commit()
