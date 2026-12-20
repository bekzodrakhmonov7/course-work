"""The mail server the wiki sends through, for the whole wiki: host, port, TLS mode, user name, password, timeout and
sender address, set by a system administrator (GLOSSARY "Wiki-wide setting").

The password is kept encrypted with the data keys and read back only as set or not. The settings are read for each
request that may send mail, so a change holds from the next mail sent.

An installation sends no mail in the clear (ADR-0029): anywhere but in development the TLS mode none is refused, when
it is set and again when a mail is to be sent, so neither a setting from before the rule nor today's values send one.
The one exception is the demonstration's mail catcher (`MAIL_CATCHER`).
"""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from course_work.config import Settings
from course_work.data_keys import DataKeys
from course_work.models import MailSettings as MailSettingsRow
from course_work.models import MailTls
from course_work.security_events import EventType
from course_work.services.wiki_wide_settings import SECRET, WikiWideSetting

# The settings in force until a system administrator sets others: the mail catcher that
# `docker compose -f compose.development.yaml up` starts, which takes mail on port 1025 without credentials or TLS.
HOST = "127.0.0.1"
PORT = 1025
TLS = MailTls.none
TIMEOUT_SECONDS = 10
SENDER = "Wiki <wiki@localhost>"
# The bounds of what a system administrator sets.
HOST_LENGTH_AT_MOST = 253
PORT_AT_LEAST, PORT_AT_MOST = 1, 65535
USERNAME_LENGTH_AT_MOST = 254
PASSWORD_LENGTH_AT_MOST = 500
TIMEOUT_SECONDS_AT_LEAST, TIMEOUT_SECONDS_AT_MOST = 1, 300
SENDER_LENGTH_AT_MOST = 320

# The one mail server an installation may send to in the clear: the mail catcher of the demonstration, by its name
# and port inside the project (compose.demo.yaml), which speaks no TLS and delivers nothing; and only where the
# installation says it is the demonstration (WIKI_MAIL_CATCHER, set by that file alone).
MAIL_CATCHER = ("mailpit", 1025)
IN_THE_CLEAR_REFUSED = "An installation sends no mail in the clear: set the TLS mode to starttls or tls."


def in_the_clear_is_refused(host: str, port: int, tls: MailTls, settings: Settings) -> bool:
    """Whether mail to this server would go unencrypted where it may not: the TLS mode is none, the wiki is not in
    development, and the server is not the mail catcher of a demonstration."""
    if tls is not MailTls.none or settings.environment == "development":
        return False
    return not (settings.mail_catcher and (host, port) == MAIL_CATCHER)


MAIL_SETTINGS = WikiWideSetting(
    MailSettingsRow,
    {
        "host": HOST,
        "port": PORT,
        "tls": TLS,
        "username": None,
        "password": SECRET,
        "timeout_seconds": TIMEOUT_SECONDS,
        "sender": SENDER,
    },
    EventType.mail_settings_set,
)


@dataclass(frozen=True)
class MailServer:
    """The mail server in force and how to reach it; the password decrypted. Without a user name the wiki does not
    sign in to it."""

    host: str
    port: int
    tls: MailTls
    username: str | None
    password: str | None
    timeout_seconds: int
    sender: str

    def __repr__(self) -> str:
        return f"MailServer({self.host}:{self.port}, tls={self.tls.value}, username={self.username!r})"


async def mail_server(session: AsyncSession, data_keys: DataKeys) -> MailServer:
    """The mail server in force: what a system administrator set, or today's values until one does."""
    values = await MAIL_SETTINGS.get(session)
    values["password"] = await MAIL_SETTINGS.secret(session, "password", data_keys)
    return MailServer(**values)
