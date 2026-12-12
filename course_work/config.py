import logging
import os
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from course_work.data_keys import DataKeys, MalformedDataKeys

# The settings that are secrets (SR-10): the data keys, each database account's address with its password, the mail
# server's password. Each can be given as a file instead: the setting of the same name ending in `_file`
# (WIKI_DATA_KEYS_FILE, WIKI_DATABASE_URL_FILE, ...) names it.
SECRET_SETTINGS = (
    "data_keys",
    "database_url",
    "worker_database_url",
    "expirer_database_url",
    "owner_database_url",
    "superuser_database_url",
    "smtp_password",
)

# The mail server's password is empty where the mail server asks for none.
MAY_BE_EMPTY = ("smtp_password",)


# The environment names of values that were settings of the installation and are now wiki-wide settings, set on the
# administration page (GLOSSARY "Wiki-wide setting"). They are no longer read; one still set is warned of at start-up
# (`warn_of_moved_settings`). Each group of settings moved to the page adds its names here.
MOVED_TO_THE_PAGE: tuple[str, ...] = ()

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
    # A session ends after this many minutes without a request, and this many hours after it was opened however used
    # (docs/adr/0020).
    session_idle_minutes: int = Field(default=30, gt=0)
    session_lifetime_hours: int = Field(default=12, gt=0)
    # Comma-separated list of allowed CORS origins. Defaults to local dev origins. A request that changes data is
    # taken only from these and from `public_url`: the wiki's own pages.
    cors_origins: str = "http://localhost:3000,http://localhost:8000"

    # Email. The defaults are the mail catcher that `docker compose -f compose.development.yaml up`
    # starts, which takes mail on port 1025 without credentials or TLS.
    smtp_host: str = "127.0.0.1"
    smtp_port: int = 1025
    smtp_username: str | None = None
    smtp_password: str | None = None
    # "none" sends in the clear, "starttls" upgrades the connection after
    # connecting (usually port 587), "tls" connects encrypted (usually port 465).
    smtp_tls: Literal["none", "starttls", "tls"] = "none"
    smtp_timeout_seconds: float = 10
    # The address the wiki's emails come from.
    mail_from: str = "Wiki <wiki@localhost>"
    # Where people reach the wiki in a browser: the frontend's address. Links in
    # emails are built on it.
    public_url: str = "http://localhost:3000"

    # Where the bytes of attachments are kept on disk. A relative path is taken
    # from the project root.
    attachments_dir: str = "var/attachments"
    # The largest attachment, in MB, whatever its attachment type.
    largest_attachment_mb: int = Field(default=25, gt=0)
    # The largest a Word, Excel or PowerPoint file may unpack to, in MB, by the
    # sizes its archive declares for its members; it is not unpacked to find out.
    largest_unpacked_attachment_mb: int = Field(default=100, gt=0)

    # After how many minutes of a version's indexing being delayed, counted from its save, system
    # administrators see a notice of it.
    indexing_delay_notice_minutes: int = Field(default=15, gt=0)

    # How many of the chat session's last exchanges the answering model receives with the question asked now.
    chat_exchanges_sent: int = Field(default=3, ge=0)
    # How many sentences of the passages found the answering model is given, the best by the reranking model, numbered
    # from 1 as quote numbers (docs/adr/0023).
    sentences_given: int = Field(default=10, gt=0)
    # The most tokens the prompt sent to the answering model may be, estimated (SR-12): the oldest earlier exchanges,
    # then the worst passages, are left out until it fits; nothing is refused. An Ollama model is given room for this
    # and its answer. The default holds the system prompt and eight passages of the largest size the chunker makes
    # (500 tokens of its tokenizer and the overlap, about 2,900 characters of English, some 1,700 tokens by the
    # estimate each, 15,400 in all) with about 1,000 to spare, room for the question asked now.
    prompt_max_tokens: int = Field(default=16_500, gt=0)
    # The longest question, in characters; a longer one is refused before anything is searched (SR-12).
    question_max_chars: int = Field(default=2000, gt=0)
    # How many questions one person may post in 60 seconds, across hubs (SR-12).
    questions_per_minute: int = Field(default=20, gt=0)
    # How many tokens, in and out, one person and one hub may use a UTC day, summed from the question records
    # (SR-12). Questions already running may pass them.
    user_daily_tokens: int = Field(default=200_000, gt=0)
    hub_daily_tokens: int = Field(default=2_000_000, gt=0)
    # How many versions of one hub may wait to be indexed (SR-12): with that many waiting, a save, a restore, a new page
    # or an upload that would write indexing work in the hub is refused until some are indexed. Saves at once may pass
    # it by a few.
    max_waiting_indexing_jobs: int = Field(default=100, gt=0)
    # How long the answering model is waited for, in seconds: for its first token, and between one token and the
    # next. Past either the question ends failed; the whole answer has no cap.
    answer_first_token_wait_seconds: float = Field(default=120, gt=0)
    answer_between_tokens_wait_seconds: float = Field(default=60, gt=0)

    # The settings for tests only (course_work/settings_for_tests.py): read only by the test build; a normal installation
    # with any of them set refuses to start.
    test_datamarking_off: bool = False
    test_content_scan_off: bool = False
    test_without_hub_filter: bool = False
    test_meaning_only: bool = False

    # The configuration file that registers the providers and their models (see providers.example.toml). A
    # relative path is taken from the project root.
    providers_file: str = "providers.toml"
    ai_chunk_tokenizer: str = "sentence-transformers/all-MiniLM-L6-v2"
    ai_chunk_size: int = 500
    ai_chunk_overlap: int = 50

    # The secret files. A secret is read from its file when one is named, the whitespace around it left out, and from
    # the environment or the environment file otherwise, as in development. A file named and missing, unreadable or
    # empty (but the mail server's password) stops whatever is starting. A relative path is taken from the working
    # directory.
    data_keys_file: Path | None = None
    database_url_file: Path | None = None
    worker_database_url_file: Path | None = None
    expirer_database_url_file: Path | None = None
    owner_database_url_file: Path | None = None
    superuser_database_url_file: Path | None = None
    smtp_password_file: Path | None = None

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
            if not values[name] and name not in MAY_BE_EMPTY:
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
