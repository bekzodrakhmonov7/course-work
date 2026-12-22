"""Sending email: the one way the wiki's mail leaves it.

Callers build an `Email` and hand it to a `Mailer`. The application's mailer
speaks SMTP with the mail server in force, a wiki-wide setting read for each
request (`course_work/services/mail_settings.py`); tests put a recorder in its
place.
"""

import asyncio
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from html import escape
from typing import Protocol

from course_work.config import get_settings
from course_work.models import MailTls
from course_work.services.mail_settings import IN_THE_CLEAR_REFUSED, MailServer, in_the_clear_is_refused


class MailError(Exception):
    """The email could not be handed to the mail server."""


@dataclass(frozen=True)
class Email:
    """One message to one address: plain text, with an HTML version of the same."""

    to: str
    subject: str
    text: str
    html: str


def link_email(
    *,
    to: str,
    subject: str,
    opening: str,
    purpose: str,
    link_label: str,
    after_link_label: str = "",
    closing: str,
    public_url: str,
    path: str,
    token: str,
    expires_at: datetime,
) -> Email:
    """The email that carries a single-use link, as invitations and password resets send it.

    The link opens the page of the frontend at `path` with the token in the
    query string: <public address><path>?token=<token>. `opening` says why the
    email came, `purpose` what the link is for ("choose a new password"),
    `link_label` (with `after_link_label` behind it) is the link's wording in
    the HTML version, and `closing` is for whoever did not expect the email.
    """
    link = f"{public_url}{path}?token={token}"
    expires = f"{expires_at.day} {expires_at:%B %Y, %H:%M} UTC"
    text = (
        f"Hello,\n\n"
        f"{opening}\n\n"
        f"Open this link to {purpose}:\n\n"
        f"{link}\n\n"
        f"The link works once and expires on {expires}.\n\n"
        f"{closing}\n"
    )
    html = (
        f"<p>Hello,</p>"
        f"<p>{escape(opening)}</p>"
        f'<p><a href="{escape(link)}">{escape(link_label)}</a>{escape(after_link_label)}.</p>'
        f"<p>If the link above does not open, copy this address into your browser:<br>{escape(link)}</p>"
        f"<p>The link works once and expires on {escape(expires)}.</p>"
        f"<p>{escape(closing)}</p>"
    )
    return Email(to=to, subject=subject, text=text, html=html)


def notice_email(*, to: str, subject: str, what_happened: str) -> Email:
    """The email that tells a user of something done to their account. It carries no link."""
    closing = "If this was not you, tell a system administrator."
    return Email(
        to=to,
        subject=subject,
        text=f"Hello,\n\n{what_happened}\n\n{closing}\n",
        html=f"<p>Hello,</p><p>{escape(what_happened)}</p><p>{escape(closing)}</p>",
    )


class Mailer(Protocol):
    async def send(self, email: Email) -> None:
        """Hand the email to the mail server, or raise `MailError`."""


class SmtpMailer:
    """Sends through the mail server given, from its sender address."""

    def __init__(self, server: MailServer):
        self._server = server

    async def send(self, email: Email) -> None:
        server = self._server
        # Asked here too, not only when the settings are set: every mail of the wiki leaves through this method.
        if in_the_clear_is_refused(server.host, server.port, server.tls, get_settings()):
            raise MailError(IN_THE_CLEAR_REFUSED)
        message = EmailMessage()
        message["From"] = self._server.sender
        message["To"] = email.to
        message["Subject"] = email.subject
        message.set_content(email.text)
        message.add_alternative(email.html, subtype="html")
        try:
            # smtplib blocks, so it runs off the event loop.
            await asyncio.to_thread(self._deliver, message)
        except smtplib.SMTPResponseException as error:
            # The server's own words, not the bytes smtplib holds them in.
            said = error.smtp_error.decode(errors="replace") if isinstance(error.smtp_error, bytes) else error.smtp_error
            raise MailError(f"{error.smtp_code} {said}") from error
        except (OSError, smtplib.SMTPException) as error:
            raise MailError(str(error) or type(error).__name__) from error

    def _deliver(self, message: EmailMessage) -> None:
        server = self._server
        # smtplib's own default does not check the server's certificate; this one does,
        # so nobody between the wiki and the mail server can read the links.
        verified = ssl.create_default_context()
        if server.tls is MailTls.tls:
            smtp = smtplib.SMTP_SSL(server.host, server.port, timeout=server.timeout_seconds, context=verified)
        else:
            smtp = smtplib.SMTP(server.host, server.port, timeout=server.timeout_seconds)
        with smtp:
            if server.tls is MailTls.starttls:
                smtp.starttls(context=verified)
            if server.username:
                smtp.login(server.username, server.password or "")
            smtp.send_message(message)
