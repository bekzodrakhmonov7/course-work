import logging
import os
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from course_work.data_keys import DataKeys, MalformedDataKeys

# The settings that are secrets (SR-10): the data keys and each database account's address with its password. Each
# can be given as a file instead: the setting of the same name ending in `_file`
# (WIKI_DATA_KEYS_FILE, WIKI_DATABASE_URL_FILE, ...) names it.
SECRET_SETTINGS = (
    "data_keys",
    "database_url",
    "worker_database_url",
    "expirer_database_url",
    "owner_database_url",
    "superuser_database_url",
)


# The environment names of values that were settings of the installation and are now wiki-wide settings, set on the
# administration page (GLOSSARY "Wiki-wide setting"). They are no longer read; one still set is warned of at start-up
# (`warn_of_moved_settings`).
MOVED_TO_THE_PAGE: tuple[str, ...] = (
    # Session times.
    "WIKI_SESSION_IDLE_MINUTES",
    "WIKI_SESSION_LIFETIME_HOURS",
    # Attachments and indexing.
    "WIKI_LARGEST_ATTACHMENT_MB",
    "WIKI_LARGEST_UNPACKED_ATTACHMENT_MB",
    "WIKI_INDEXING_DELAY_NOTICE_MINUTES",
    "WIKI_MAX_WAITING_INDEXING_JOBS",
    "WIKI_AI_CHUNK_SIZE",
    "WIKI_AI_CHUNK_OVERLAP",
    # The assistant and the usage limits.
    "WIKI_CHAT_EXCHANGES_SENT",
    "WIKI_SENTENCES_GIVEN",
    "WIKI_PROMPT_MAX_TOKENS",
    "WIKI_QUESTION_MAX_CHARS",
    "WIKI_ANSWER_FIRST_TOKEN_WAIT_SECONDS",
    "WIKI_ANSWER_BETWEEN_TOKENS_WAIT_SECONDS",
    "WIKI_QUESTIONS_PER_MINUTE",
    "WIKI_USER_DAILY_TOKENS",
    "WIKI_HUB_DAILY_TOKENS",
    # The mail server, its password's secret file included (course_work/services/mail_settings.py).
    "WIKI_SMTP_HOST",
    "WIKI_SMTP_PORT",
    "WIKI_SMTP_USERNAME",
    "WIKI_SMTP_PASSWORD",
    "WIKI_SMTP_PASSWORD_FILE",
    "WIKI_SMTP_TLS",
    "WIKI_SMTP_TIMEOUT_SECONDS",
    "WIKI_MAIL_FROM",
)

logger = logging.getLogger(__name__)


def warn_of_moved_settings(environment: Mapping[str, str] = os.environ) -> None:
    """Log a warning naming each value of `MOVED_TO_THE_PAGE` set in `environment`, never its value: it is ignored."""
    for name in MOVED_TO_THE_PAGE:
        if name in environment:
            logger.warning(
                "%s is set in the environment, and is ignored: it is now a wiki-wide setting, set on the "
                "administration page. Remove it from the environment file.",
                name,
            )


def warn_of_the_mail_catcher(settings: "Settings") -> None:
    """Log a warning where an installation says it is the demonstration (`mail_catcher`): mail to its mail catcher
    goes unencrypted."""
    if settings.mail_catcher and settings.environment != "development":
        logger.warning(
            "WIKI_MAIL_CATCHER is set: this is the demonstration, and mail to its mail catcher (mailpit, port 1025) "
            "is sent without TLS. Not for an installation: start the wiki with `make up`, and remove the setting "
            "from the environment file if it is there."
        )


class SecretFileUnreadable(RuntimeError):
    """A secret file was named and is missing, cannot be read or is empty. Says the file, never what is in one."""


class DataKeysUnusable(RuntimeError):
    """The data keys are not given, or are malformed. Says where they were looked for, never what they hold."""


class Settings(BaseSettings):
    # A refused value is never shown in the refusal: it may be a secret.
    model_config = SettingsConfigDict(env_file=".env", env_prefix="WIKI_", extra="ignore", hide_input_in_errors=True)

    app_name: str = "Wiki"
    environment: str = "development"
    # The Postgres started by `docker compose -f compose.development.yaml up`. 127.0.0.1 and not
    # localhost: the port is published on IPv4 only, and on Windows every new connection
    # to "localhost" first spends two seconds trying IPv6.
    #
    # One database account per part of the wiki (SR-04, SR-09, docs/adr/0021), each bound by row-level security: the
    # API's, the indexing worker's, and that of the job removing expired question records. The tables belong to the
    # owner's, which only the migrations and the wiki's own commands use; the superuser's only creates the accounts
    # (`python -m course_work.database_accounts`). The defaults are for development only.
    database_url: str = "postgresql+asyncpg://wiki_api:wiki_api@127.0.0.1:5432/course_work"
    worker_database_url: str = "postgresql+asyncpg://wiki_worker:wiki_worker@127.0.0.1:5432/course_work"
    expirer_database_url: str = "postgresql+asyncpg://wiki_expirer:wiki_expirer@127.0.0.1:5432/course_work"
    owner_database_url: str = "postgresql+asyncpg://wiki_owner:wiki_owner@127.0.0.1:5432/course_work"
    superuser_database_url: str = "postgresql+asyncpg://postgres:postgres@127.0.0.1:5432/course_work"
    # The data keys (ADR-0026, course_work/data_keys.py), which authenticator secrets are encrypted with: one per
    # line, a key number and 32 random bytes in base64. No default: the API and the worker do not start without them
    # (`required_data_keys`); the commands that do not need them are given none.
    data_keys: str | None = Field(default=None, repr=False)
    # Comma-separated list of allowed CORS origins. Defaults to local dev origins. A request that changes data is
    # taken only from these and from `public_url`: the wiki's own pages.
    cors_origins: str = "http://localhost:3000,http://localhost:8000"

    # Where people reach the wiki in a browser: the frontend's address. Links in
    # emails are built on it.
    public_url: str = "http://localhost:3000"

    # Whether the installation is the demonstration, whose mail catcher takes mail without TLS: true only in
    # compose.demo.yaml. Anywhere but in development the wiki sends no mail in the clear, but to that mail catcher
    # where this says it is there (course_work/services/mail_settings.py, ADR-0029).
    mail_catcher: bool = False

    # Where the bytes of attachments are kept on disk. A relative path is taken
    # from the project root.
    attachments_dir: str = "var/attachments"

    # The malware scanner every attachment's bytes pass before they are stored or handed over (docs/adr/0031): the
    # address of a ClamAV `clamd`, as host or host:port (3310 unless named). None by default, for development only,
    # where attachments are then not scanned: any other installation that names none refuses to start
    # (course_work/services/malware_scan.py).
    malware_scanner: str | None = None

    # The settings for tests only (course_work/settings_for_tests.py): read only by the test build; a normal installation
    # with any of them set refuses to start.
    test_datamarking_off: bool = False
    test_content_scan_off: bool = False
    test_without_hub_filter: bool = False
    test_meaning_only: bool = False

    # The configuration file that registers the providers and their models (see providers.example.toml). A
    # relative path is taken from the project root.
    providers_file: str = "providers.toml"
    # The certificate of the installation's internal authority (`make secrets`, docs/adr/0030), by which the wiki
    # checks the providers that answer inside the installation over TLS: the local model runtime and the two TEI
    # services. Not a secret. None, as in development, and only the public authorities are believed.
    internal_ca_file: Path | None = None
    # The tokenizer passages are measured by; their size and overlap are a wiki-wide setting.
    ai_chunk_tokenizer: str = "sentence-transformers/all-MiniLM-L6-v2"

    # The log destination (GLOSSARY, docs/adr/0032): the organisation's own log system, on another machine, which the
    # worker sends every security event to, by syslog over TLS (RFC 5425). No host: nothing is sent, and the events
    # stay in the wiki's database only. The folder holds the authority the destination's certificate is checked
    # against (ca.crt) and the certificate and key the wiki proves itself with (client.crt, client.key). A relative
    # path is taken from the working directory.
    log_destination_host: str = ""
    log_destination_port: int = 6514
    log_destination_folder: Path = Path("secrets/log_destination")

    # The secret files. A secret is read from its file when one is named, the whitespace around it left out, and from
    # the environment or the environment file otherwise, as in development. A file named and missing, unreadable or
    # empty stops whatever is starting. A relative path is taken from the working
    # directory.
    data_keys_file: Path | None = None
    database_url_file: Path | None = None
    worker_database_url_file: Path | None = None
    expirer_database_url_file: Path | None = None
    owner_database_url_file: Path | None = None
    superuser_database_url_file: Path | None = None

    @model_validator(mode="before")
    @classmethod
    def _secrets_from_their_files(cls, values: Any) -> Any:
        if not isinstance(values, dict):
            return values
        values = dict(values)
        for name in SECRET_SETTINGS:
            file = values.get(f"{name}_file")
            if file in (None, ""):
                # An empty setting names no file.
                values.pop(f"{name}_file", None)
                continue
            try:
                values[name] = Path(file).read_text(encoding="utf-8").strip()
            except (OSError, UnicodeDecodeError) as error:
                reason = error.strerror if isinstance(error, OSError) and error.strerror else "it is not text"
                # Not chained to the error: a decoding error carries the bytes it could not read.
                raise SecretFileUnreadable(
                    f"The secret file {file} named by WIKI_{name.upper()}_FILE is missing or cannot be read ({reason})."
                ) from None
            if not values[name]:
                raise SecretFileUnreadable(f"The secret file {file} named by WIKI_{name.upper()}_FILE is empty.")
        if values.get("data_keys"):
            try:
                DataKeys.parse(values["data_keys"])
            except MalformedDataKeys as malformed:
                file = values.get("data_keys_file")
                source = f"the secret file {file} named by WIKI_DATA_KEYS_FILE" if file else "WIKI_DATA_KEYS"
                raise DataKeysUnusable(f"The data keys in {source} are malformed: {malformed}.") from None
        return values

    @field_validator("public_url")
    @classmethod
    def _without_trailing_slash(cls, value: str) -> str:
        return value.rstrip("/")

    @property
    def own_origins(self) -> frozenset[str]:
        """The origins of the wiki's own pages: `public_url`'s and those of `cors_origins`."""
        origins = {origin_of(self.public_url)}
        origins.update(origin_of(o.strip()) for o in self.cors_origins.split(",") if o.strip())
        return frozenset(origins)

    @property
    def sqlalchemy_database_url(self) -> str:
        return asyncpg_url(self.database_url)

    def url_of(self, account: str) -> str:
        """The asyncpg URL of one database account: "api", "worker", "expirer", "owner" or "superuser"."""
        return asyncpg_url(self.database_url if account == "api" else getattr(self, f"{account}_database_url"))

    def required_data_keys(self) -> DataKeys:
        """The data keys, without which the API and the worker do not start.

        Raises `DataKeysUnusable` when none are given, naming the settings that give them.
        """
        if not self.data_keys:
            raise DataKeysUnusable(
                "The wiki does not start without its data keys: neither WIKI_DATA_KEYS_FILE nor WIKI_DATA_KEYS "
                "gives them. "
                "`make secrets` writes a first data key into secrets/data_keys."
            )
        return DataKeys.parse(self.data_keys)


def asyncpg_url(url: str) -> str:
    return url.replace("postgresql://", "postgresql+asyncpg://", 1) if url.startswith("postgresql://") else url


def origin_of(url: str) -> str:
    """The origin of a URL as a browser sends it in `Origin`: scheme, host and a port other than the default."""
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    host = parts.hostname or ""
    if ":" in host:  # IPv6
        host = f"[{host}]"
    try:
        port = parts.port
    except ValueError:
        port = None
    default_port = {"http": 80, "https": 443}.get(scheme)
    return f"{scheme}://{host}" + (f":{port}" if port is not None and port != default_port else "")


@lru_cache
def get_settings() -> Settings:
    return Settings()
