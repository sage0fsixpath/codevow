"""In-app notifications, mirrored to email for members who opted in and verified their address."""
from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import utcnow
from .mail import send_safely
from .models import Membership, Notification, OneTimeToken, User
from .security import new_token, token_hash


def notify(db: Session, request, org_id: str, kind: str, title: str, link: str = "", roles: set[str] | None = None,
           exclude_user: str | None = None) -> int:
    q = select(User, Membership.role).join(Membership, Membership.user_id == User.id).where(Membership.org_id == org_id)
    sent = 0
    settings, mailer = request.app.state.settings, request.app.state.mailer
    for user, role in db.execute(q).all():
        if (roles and role not in roles) or user.id == exclude_user:
            continue
        db.add(Notification(org_id=org_id, user_id=user.id, kind=kind, title=title[:300], link=link))
        if user.notify_email and user.email_verified_at:
            send_safely(mailer, user.email, f"[Codevow] {title}",
                        f"{title}\n\n{settings.public_url}{link}\n\n"
                        f"Change email notifications: {settings.public_url}/app/account")
        sent += 1
    return sent


def issue_token(db: Session, purpose: str, email: str, hours: int, **fields) -> str:
    token = new_token("cvt_")
    db.add(OneTimeToken(purpose=purpose, token_hash=token_hash(token), email=email,
                        expires_at=utcnow() + timedelta(hours=hours), **fields))
    return token


def take_token(db: Session, purpose: str, token: str, consume: bool = True) -> OneTimeToken | None:
    row = db.scalar(select(OneTimeToken).where(OneTimeToken.token_hash == token_hash(token),
                                               OneTimeToken.purpose == purpose))
    if row is None or row.used_at is not None or row.expires_at < utcnow():
        return None
    if consume:
        row.used_at = utcnow()
    return row
