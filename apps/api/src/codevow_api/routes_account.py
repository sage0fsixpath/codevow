"""Email verification, password reset, profile, account deletion, invitations."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import plans
from .db import utcnow
from .deps import SESSION_COOKIE, audit, current_auth, current_user, error, get_db, require_org
from .mail import send_safely
from .models import ROLES, Membership, OneTimeToken, Organization, User, UserSession
from .notify import issue_token, take_token
from .security import hash_password, verify_password

router = APIRouter(prefix="/api/v1", tags=["account"])


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class ResetRequestIn(BaseModel):
    email: str = Field(max_length=320)


class ResetIn(TokenIn):
    password: str = Field(min_length=12, max_length=256)


class ProfileIn(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    notify_email: bool | None = None


class DeleteMeIn(BaseModel):
    password: str = Field(max_length=256)


class InviteIn(BaseModel):
    email: str = Field(pattern=r"^[^@\s]{1,64}@[^@\s]{1,255}\.[^@\s]{2,63}$", max_length=320)
    role: str = Field(pattern="^(" + "|".join(ROLES) + ")$")


def send_verification(db: Session, request: Request, user: User) -> None:
    token = issue_token(db, "verify", user.email, hours=48, user_id=user.id)
    url = f"{request.app.state.settings.public_url}/verify-email?token={token}"
    send_safely(request.app.state.mailer, user.email, "Confirm your email for Codevow",
                f"Hi {user.name},\n\nConfirm this address for your Codevow account:\n{url}\n\n"
                "The link expires in 48 hours. If you did not sign up, ignore this email.")


# ------------------------------------------------------------------ verification & reset

@router.post("/auth/verify-email/send", status_code=202)
def resend_verification(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.email_verified_at:
        return {"status": "already_verified"}
    send_verification(db, request, user)
    db.commit()
    return {"status": "sent"}


@router.post("/auth/verify-email")
def verify_email(body: TokenIn, request: Request, db: Session = Depends(get_db)):
    t = take_token(db, "verify", body.token)
    user = db.get(User, t.user_id) if t else None
    if user is None or user.email != t.email:
        raise error(400, "invalid_token", "This link is invalid or has expired. Request a new one from your account page.")
    user.email_verified_at = user.email_verified_at or utcnow()
    audit(db, request, "user.email_verified", user=user, target=user.id)
    db.commit()
    return {"status": "verified"}


@router.post("/auth/password-reset/request", status_code=202)
def request_reset(body: ResetRequestIn, request: Request, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email.strip().lower()))
    if user is not None:  # same answer either way: no account enumeration
        token = issue_token(db, "reset", user.email, hours=1, user_id=user.id)
        url = f"{request.app.state.settings.public_url}/reset-password?token={token}"
        send_safely(request.app.state.mailer, user.email, "Reset your Codevow password",
                    f"Someone asked to reset the password for {user.email}.\n\nChoose a new password:\n{url}\n\n"
                    "The link expires in 1 hour and works once. If this was not you, ignore this email.")
        audit(db, request, "user.password_reset_requested", user=user, target=user.id)
        db.commit()
    return {"status": "If an account uses that email, a reset link is on its way."}


@router.post("/auth/password-reset")
def reset_password(body: ResetIn, request: Request, db: Session = Depends(get_db)):
    t = take_token(db, "reset", body.token)
    user = db.get(User, t.user_id) if t else None
    if user is None:
        raise error(400, "invalid_token", "This reset link is invalid, used or expired. Request a new one.")
    user.password_hash = hash_password(body.password)
    user.email_verified_at = user.email_verified_at or utcnow()  # they received mail at this address
    for s in db.scalars(select(UserSession).where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))):
        s.revoked_at = utcnow()  # sign out everywhere
    audit(db, request, "user.password_reset", user=user, target=user.id)
    db.commit()
    return {"status": "Password changed. Sign in with the new password."}


# ------------------------------------------------------------------ profile & deletion

@router.patch("/auth/me")
def update_me(body: ProfileIn, auth=Depends(current_auth), db: Session = Depends(get_db)):
    user = db.get(User, auth[1].id)
    if body.name is not None:
        user.name = body.name.strip()
    if body.notify_email is not None:
        user.notify_email = body.notify_email
    db.commit()
    return {"name": user.name, "notify_email": user.notify_email}


@router.get("/auth/profile")
def profile(user: User = Depends(current_user)):
    return {"name": user.name, "email": user.email, "email_verified": user.email_verified_at is not None,
            "notify_email": user.notify_email, "created_at": user.created_at}


@router.delete("/auth/me", status_code=204)
def delete_me(body: DeleteMeIn, request: Request, response: Response, user: User = Depends(current_user),
              db: Session = Depends(get_db)):
    if not verify_password(body.password, user.password_hash):
        raise error(403, "invalid_credentials", "Password is incorrect.")
    blocking, solo = [], []
    for m in db.scalars(select(Membership).where(Membership.user_id == user.id, Membership.role == "owner")):
        members = db.scalar(select(func.count()).select_from(Membership).where(Membership.org_id == m.org_id))
        owners = db.scalar(select(func.count()).select_from(Membership)
                           .where(Membership.org_id == m.org_id, Membership.role == "owner"))
        org = db.get(Organization, m.org_id)
        if owners == 1 and members > 1:
            blocking.append(org.slug)
        elif members == 1:
            solo.append(org)
    if blocking:
        raise error(409, "sole_owner", f"Make someone else an owner of {', '.join(blocking)} first, or delete those organizations.")
    for org in solo:  # organizations where they are the only member go with them
        audit(db, request, "organization.deleted", target=org.slug, reason="owner account deleted")
        db.delete(org)
    audit(db, request, "user.deleted", target=user.email)
    db.delete(user)
    db.commit()
    response.delete_cookie(SESSION_COOKIE, path="/")


# ------------------------------------------------------------------ invitations

def _invite_dict(t: OneTimeToken) -> dict:
    return {"id": t.id, "email": t.email, "role": t.role, "created_at": t.created_at, "expires_at": t.expires_at}


@router.get("/organizations/{org_slug}/invitations")
def list_invites(org_slug: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "manage")
    rows = db.scalars(select(OneTimeToken).where(OneTimeToken.org_id == org.id, OneTimeToken.purpose == "invite",
                                                 OneTimeToken.used_at.is_(None), OneTimeToken.expires_at > utcnow())
                      .order_by(OneTimeToken.created_at.desc())).all()
    return {"items": [_invite_dict(t) for t in rows]}


@router.post("/organizations/{org_slug}/invitations", status_code=201)
def invite(org_slug: str, body: InviteIn, request: Request, user: User = Depends(current_user),
           db: Session = Depends(get_db)):
    org, me = require_org(db, user, org_slug, "manage")
    if body.role == "owner" and me.role != "owner":
        raise error(403, "forbidden", "Only owners can invite owners.")
    email = body.email.strip().lower()
    existing = db.scalar(select(Membership).join(User, User.id == Membership.user_id)
                         .where(Membership.org_id == org.id, User.email == email))
    if existing:
        raise error(409, "already_member", "That person is already a member.")
    plans.require(db, request.app.state.settings, org, "members")
    token = issue_token(db, "invite", email, hours=7 * 24, org_id=org.id, role=body.role, created_by=user.id)
    url = f"{request.app.state.settings.public_url}/invite?token={token}"
    send_safely(request.app.state.mailer, email, f"{user.name} invited you to {org.name} on Codevow",
                f"{user.name} ({user.email}) invited you to join {org.name} on Codevow as {body.role}.\n\n"
                f"Accept the invitation:\n{url}\n\nThe link expires in 7 days.")
    audit(db, request, "member.invited", org_id=org.id, user=user, target=email, role=body.role)
    db.commit()
    return {"email": email, "role": body.role}


@router.delete("/organizations/{org_slug}/invitations/{invite_id}", status_code=204)
def revoke_invite(org_slug: str, invite_id: str, request: Request, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    org, _ = require_org(db, user, org_slug, "manage")
    t = db.scalar(select(OneTimeToken).where(OneTimeToken.id == invite_id, OneTimeToken.org_id == org.id,
                                             OneTimeToken.purpose == "invite"))
    if t is None:
        raise error(404, "not_found", "Invitation not found.")
    t.used_at = utcnow()
    audit(db, request, "member.invitation_revoked", org_id=org.id, user=user, target=t.email)
    db.commit()


@router.post("/invitations/preview")
def preview_invite(body: TokenIn, db: Session = Depends(get_db)):
    t = take_token(db, "invite", body.token, consume=False)
    if t is None:
        raise error(400, "invalid_token", "This invitation is invalid, used or expired. Ask for a new one.")
    org = db.get(Organization, t.org_id)
    return {"organization": org.name, "role": t.role, "email": t.email}


@router.post("/invitations/accept")
def accept_invite(body: TokenIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    t = take_token(db, "invite", body.token, consume=False)
    if t is None:
        raise error(400, "invalid_token", "This invitation is invalid, used or expired. Ask for a new one.")
    if t.email != user.email:
        raise error(403, "wrong_account", f"This invitation was sent to {t.email}. Sign in with that address to accept it.")
    org = db.get(Organization, t.org_id)
    if not db.scalar(select(Membership).where(Membership.org_id == org.id, Membership.user_id == user.id)):
        db.add(Membership(org_id=org.id, user_id=user.id, role=t.role))
    t.used_at = utcnow()
    user = db.get(User, user.id)
    user.email_verified_at = user.email_verified_at or utcnow()  # the link proved they own the address
    audit(db, request, "member.joined", org_id=org.id, user=user, target=user.email, role=t.role)
    db.commit()
    return {"slug": org.slug, "name": org.name, "role": t.role}
