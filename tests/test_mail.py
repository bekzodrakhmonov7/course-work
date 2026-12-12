"""The SMTP mailer checks the mail server's certificate whenever the connection is encrypted."""

import smtplib
import ssl

import pytest

from course_work.models import MailTls
from course_work.services.mail import Email, SmtpMailer
from course_work.services.mail_settings import MailServer


class FakeServer:
    """Stands in for smtplib's SMTP and SMTP_SSL: records the TLS context it was given."""

    contexts: list[ssl.SSLContext | None]

    def __init__(self, host, port, timeout=None, context=None):
        self.connect_context = context

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        type(self).contexts.append(context)

    def send_message(self, message):
        if self.connect_context is not None:
            type(self).contexts.append(self.connect_context)


@pytest.mark.parametrize("mode", ["starttls", "tls"])
async def test_an_encrypted_connection_checks_the_mail_servers_certificate(monkeypatch, mode):
    FakeServer.contexts = []
    monkeypatch.setattr(smtplib, "SMTP", FakeServer)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeServer)
    server = MailServer(
        host="mail.example.com", port=587, tls=MailTls(mode), username=None, password=None, timeout_seconds=10,
        sender="Wiki <wiki@example.com>",
    )

    await SmtpMailer(server).send(Email(to="nina@example.com", subject="Hello", text="Hello", html="<p>Hello</p>"))

    [context] = FakeServer.contexts
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname
