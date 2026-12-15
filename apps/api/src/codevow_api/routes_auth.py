from __future__ import annotations

import secrets
from datetime import timedelta

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import utcnow
from .deps import SESSION_COOKIE, audit, client_ip, current_auth, error, get_db
from .models import Membership, Organization, User, UserSession
from .routes_account import send_verification
from .security import DUMMY_HASH, hash_password, new_token, token_hash, verify_password

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

EMAIL = r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,63}$"


class RegisterIn(BaseModel):
    email: str = Field(pattern=EMAIL, max_length=320)
    name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=12, max_length=256)


class LoginIn(BaseModel):
    email: str = Field(max_length=320)
    password: str = Field(max_length=256)


def _start_session(db: Session, request: Request, response: Response, user: User) -> UserSession:
    settings = request.app.state.settings
    token = new_token("cvs_")
    sess = UserSession(user_id=user.id, token_hash=token_hash(token), csrf_token=secrets.token_urlsafe(32),
                       user_agent=request.headers.get("user-agent", "")[:300], ip=client_ip(request),
                       expires_at=utcnow() + timedelta(days=settings.session_days))
    db.add(sess)
    response.set_cookie(SESSION_COOKIE, token, max_age=settings.session_days * 86400, httponly=True,
                        secure=settings.cookie_secure, samesite="lax", path="/")
    return sess


def _me(db: Session, user: User, sess: UserSession) -> dict:
    orgs = db.execute(select(Organization, Membership.role).join(Membership, Membership.org_id == Organization.id)
                      .where(Membership.user_id == user.id).order_by(Organization.name)).all()
    return {"user": {"id": user.id, "email": user.email, "name": user.name,
                     "email_verified": user.email_verified_at is not None},
            "csrf_token": sess.csrf_token,
            "organizations": [{"slug": o.slug, "name": o.name, "role": role} for o, role in orgs]}


@router.post("/register", status_code=201)
def register(body: RegisterIn, request: Request, response: Response, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if db.scalar(select(User).where(User.email == email)):
        raise error(409, "email_taken", "An account with this email already exists. Sign in instead.")
    user = User(email=email, name=body.name.strip(), password_hash=hash_password(body.password))
    db.add(user)
    db.flush()
    sess = _start_session(db, request, response, user)
    audit(db, request, "user.registered", user=user, target=user.id)
    send_verification(db, request, user)
    db.commit()
    return _me(db, user, sess)


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    key = f"{email}|{client_ip(request)}"
    login_limiter = request.app.state.login_limiter
    if login_limiter.blocked(key):
        raise error(429, "too_many_attempts", "Too many failed sign-in attempts. Try again in 15 minutes.")
    user = db.scalar(select(User).where(User.email == email))
    if not verify_password(body.password, user.password_hash if user else DUMMY_HASH) or user is None:
        login_limiter.fail(key)
        audit(db, request, "user.login_failed", target=email)
        db.commit()
        raise error(401, "invalid_credentials", "Email or password is incorrect.")
    login_limiter.reset(key)
    sess = _start_session(db, request, response, user)
    audit(db, request, "user.login", user=user, target=user.id)
    db.commit()
    return _me(db, user, sess)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, auth=Depends(current_auth), db: Session = Depends(get_db)):
    sess = db.get(UserSession, auth[0].id)
    sess.revoked_at = utcnow()
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")


@router.get("/me")
def me(auth=Depends(current_auth), db: Session = Depends(get_db)):
    sess, user = auth
    return _me(db, user, sess)


@router.get("/sessions")
def sessions(auth=Depends(current_auth), db: Session = Depends(get_db)):
    current, user = auth
    rows = db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None),
                                                UserSession.expires_at > utcnow())
                      .order_by(UserSession.last_seen_at.desc())).all()
    return {"items": [{"id": s.id, "user_agent": s.user_agent, "ip": s.ip, "created_at": s.created_at,
                       "last_seen_at": s.last_seen_at, "current": s.id == current.id} for s in rows]}


@router.delete("/sessions/{session_id}", status_code=204)
def revoke_session(session_id: str, request: Request, auth=Depends(current_auth), db: Session = Depends(get_db)):
    user = auth[1]
    sess = db.scalar(select(UserSession).where(UserSession.id == session_id, UserSession.user_id == user.id))
    if sess is None:
        raise error(404, "not_found", "Session not found.")
    sess.revoked_at = utcnow()
    audit(db, request, "user.session_revoked", user=user, target=session_id)
    db.commit()
