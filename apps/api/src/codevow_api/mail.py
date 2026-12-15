"""Outgoing email behind one small interface. No email provider is required: SMTP works with any."""
from __future__ import annotations

import logging
import os
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage

log = logging.getLogger("codevow.mail")


class Mailer:
    def send(self, to: str, subject: str, body: str) -> None:
        raise NotImplementedError


class ConsoleMailer(Mailer):
    """Development only: prints the message (including its links) to the server log."""

    def send(self, to, subject, body):
        log.warning("EMAIL (console backend, not delivered) to=%s subject=%s\n%s", to, subject, body)


@dataclass
class MemoryMailer(Mailer):
    """Tests: keeps messages in memory."""
    outbox: list[tuple[str, str, str]] = field(default_factory=list)

    def send(self, to, subject, body):
        self.outbox.append((to, subject, body))


@dataclass
class SmtpMailer(Mailer):
    host: str
    port: int
    sender: str
    user: str = ""
    password: str = ""
    tls: str = "starttls"  # starttls | ssl | none

    def send(self, to, subject, body):
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self.sender, to, subject
        msg.set_content(body)
        ctx = ssl.create_default_context()
        cls = smtplib.SMTP_SSL if self.tls == "ssl" else smtplib.SMTP
        kwargs = {"context": ctx} if self.tls == "ssl" else {}
        with cls(self.host, self.port, timeout=20, **kwargs) as s:
            if self.tls == "starttls":
                s.starttls(context=ctx)
            if self.user:
                s.login(self.user, self.password)
            s.send_message(msg)


def mailer_from_env() -> Mailer:
    if os.environ.get("CODEVOW_EMAIL_BACKEND", "console") == "smtp":
        return SmtpMailer(host=os.environ["CODEVOW_SMTP_HOST"], port=int(os.environ.get("CODEVOW_SMTP_PORT", "587")),
                          sender=os.environ["CODEVOW_SMTP_FROM"], user=os.environ.get("CODEVOW_SMTP_USER", ""),
                          password=os.environ.get("CODEVOW_SMTP_PASSWORD", ""),
                          tls=os.environ.get("CODEVOW_SMTP_TLS", "starttls"))
    return ConsoleMailer()


def send_safely(mailer: Mailer, to: str, subject: str, body: str) -> bool:
    """Email failures are logged, never turned into a 500 for the user's request."""
    try:
        mailer.send(to, subject, body)
        return True
    except Exception:  # noqa: BLE001 - transport errors vary by server
        log.exception("email to %s failed (subject=%r)", to, subject)
        return False
