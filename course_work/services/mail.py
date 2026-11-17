"""Sending email: the one way the wiki's mail leaves it.

Callers build an `Email` and hand it to a `Mailer`. The application's mailer
speaks SMTP with the settings from the environment; tests put a recorder in
its place.
"""

import asyncio
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

from course_work.config import Settings


class MailError(Exception):
    """The email could not be handed to the mail server."""


@dataclass(frozen=True)
class Email:
    """One message to one address: plain text, with an HTML version of the same."""

    to: str
    subject: str
    text: str
    html: str


class Mailer(Protocol):
    async def send(self, email: Email) -> None:
        """Hand the email to the mail server, or raise `MailError`."""


class SmtpMailer:
    """Sends through the SMTP server named in the settings."""

    def __init__(self, settings: Settings):
        self._settings = settings

    async def send(self, email: Email) -> None:
        message = EmailMessage()
        message["From"] = self._settings.mail_from
        message["To"] = email.to
        message["Subject"] = email.subject
        message.set_content(email.text)
        message.add_alternative(email.html, subtype="html")
        try:
            # smtplib blocks, so it runs off the event loop.
            await asyncio.to_thread(self._deliver, message)
        except (OSError, smtplib.SMTPException) as error:
            raise MailError(str(error)) from error

    def _deliver(self, message: EmailMessage) -> None:
        settings = self._settings
        connect = smtplib.SMTP_SSL if settings.smtp_tls == "tls" else smtplib.SMTP
        with connect(settings.smtp_host, settings.smtp_port, timeout=settings.smtp_timeout_seconds) as smtp:
            if settings.smtp_tls == "starttls":
                smtp.starttls()
            if settings.smtp_username:
                smtp.login(settings.smtp_username, settings.smtp_password or "")
            smtp.send_message(message)
