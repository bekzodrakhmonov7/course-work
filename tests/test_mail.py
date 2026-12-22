"""The SMTP mailer checks the mail server's certificate whenever the connection is encrypted, and an installation
sends no mail in the clear but to the mail catcher of a demonstration (ADR-0029)."""

import smtplib
import ssl

import pytest

from course_work.config import Settings, get_settings, warn_of_the_mail_catcher
from course_work.models import MailTls
from course_work.services.mail import Email, MailError, SmtpMailer
from course_work.services.mail_settings import MailServer


class FakeServer:
    """Stands in for smtplib's SMTP and SMTP_SSL: records the TLS context it was given."""

    contexts: list[ssl.SSLContext | None]

    # Every server a connection was opened to.
    opened: list[tuple[str, int]] = []

    def __init__(self, host, port, timeout=None, context=None):
        self.connect_context = context
        type(self).opened.append((host, port))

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


@pytest.fixture
def run_as(monkeypatch):
    """Sets the wiki's environment as an installation's configuration would: `run_as("production")`, and with
    `mail_catcher=True` as the demonstration's file does."""

    def set_(environment: str, *, mail_catcher: bool = False) -> None:
        monkeypatch.setenv("WIKI_ENVIRONMENT", environment)
        monkeypatch.setenv("WIKI_MAIL_CATCHER", "true" if mail_catcher else "false")
        get_settings.cache_clear()

    yield set_
    monkeypatch.undo()
    get_settings.cache_clear()


def _server(host: str, port: int, mode: str = "none") -> MailServer:
    return MailServer(
        host=host, port=port, tls=MailTls(mode), username=None, password=None, timeout_seconds=10,
        sender="Wiki <wiki@example.com>",
    )  # fmt: skip


HELLO = Email(to="nina@example.com", subject="Hello", text="Hello", html="<p>Hello</p>")


@pytest.fixture
def fake_server(monkeypatch):
    FakeServer.contexts = []
    FakeServer.opened = []
    monkeypatch.setattr(smtplib, "SMTP", FakeServer)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeServer)
    return FakeServer


@pytest.mark.parametrize(
    "host, port, mail_catcher",
    [
        ("mail.example.com", 25, False),
        # Today's values, in force until a system administrator sets the mail server.
        ("127.0.0.1", 1025, False),
        # The mail catcher's name, where the installation is not the demonstration.
        ("mailpit", 1025, False),
        # The demonstration, and a server that is not its mail catcher.
        ("mail.example.com", 1025, True),
        ("mailpit", 25, True),
    ],
)
async def test_an_installation_sends_no_mail_in_the_clear_and_opens_no_connection(
    run_as, fake_server, host, port, mail_catcher
):
    run_as("production", mail_catcher=mail_catcher)

    with pytest.raises(MailError) as refused:
        await SmtpMailer(_server(host, port)).send(HELLO)

    assert str(refused.value) == "An installation sends no mail in the clear: set the TLS mode to starttls or tls."
    assert fake_server.opened == []


@pytest.mark.parametrize("mode", ["starttls", "tls"])
async def test_an_installation_sends_over_tls(run_as, fake_server, mode):
    run_as("production")

    await SmtpMailer(_server("mail.example.com", 587, mode)).send(HELLO)

    assert fake_server.opened == [("mail.example.com", 587)]
    [context] = fake_server.contexts
    assert context.verify_mode == ssl.CERT_REQUIRED


async def test_the_demonstration_sends_in_the_clear_to_its_mail_catcher(run_as, fake_server):
    run_as("production", mail_catcher=True)

    await SmtpMailer(_server("mailpit", 1025)).send(HELLO)

    assert fake_server.opened == [("mailpit", 1025)]


async def test_development_sends_in_the_clear_to_its_mail_catcher(run_as, fake_server):
    run_as("development")

    await SmtpMailer(_server("127.0.0.1", 1025)).send(HELLO)

    assert fake_server.opened == [("127.0.0.1", 1025)]


def test_an_installation_that_says_it_is_the_demonstration_is_warned_of_at_start(caplog):
    for environment, mail_catcher in (("production", False), ("development", True)):
        warn_of_the_mail_catcher(Settings(environment=environment, mail_catcher=mail_catcher))
    assert caplog.records == []

    warn_of_the_mail_catcher(Settings(environment="production", mail_catcher=True))

    [warning] = caplog.records
    assert (warning.levelname, "WIKI_MAIL_CATCHER" in warning.message) == ("WARNING", True)
    assert "without TLS" in warning.message
