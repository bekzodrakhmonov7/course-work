"""The log inventory (docs/log-inventory.md) names every place the wiki's logs go, and nothing logs anywhere else.

Read from what Docker Compose resolves from the production file and its overlays, as tests/test_deployment.py reads
the deployment's other rules: nothing is started, and where the Docker command is absent the tests that need it are
skipped, with that reason. A service added to a compose file fails here until the inventory has its row and its log
is the bounded one; so does a part of the wiki that is given a log file.
"""

import configparser
import functools
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from course_work import database_accounts, worker

ROOT = Path(__file__).resolve().parent.parent
INVENTORY = ROOT / "docs" / "log-inventory.md"

PRODUCTION = "compose.production.yaml"
# Every project of the production file: alone, and with each overlay the Makefile puts on it.
PROJECTS: dict[str, tuple[str, ...]] = {
    "production": (PRODUCTION,),
    "demonstration": (PRODUCTION, "compose.demo.yaml"),
    "test build": (PRODUCTION, "compose.demo.yaml", "compose.test.yaml"),
    "the GPU to all three": (PRODUCTION, "compose.gpu.yaml"),
    "the GPU to the runtime alone": (PRODUCTION, "compose.gpu-runtime.yaml"),
}

# The logging drivers that keep a container's output in files of the server, bounded by these two options.
BOUNDED_DRIVERS = {"json-file", "local"}
# The services Docker keeps no output of: the backup's standard output is the backup, not a log.
WITHOUT_A_LOG = {"backup"}
# The default bounds: the size of a file, and how many are kept.
DEFAULT_BOUNDS = {"max-size": "10m", "max-file": "5"}

# What tells a third-party image to write a log to a file, or to log what it was sent: an argument or a setting.
TO_A_FILE_OR_IN_DETAIL = re.compile(
    r"log[-_]file|log[-_]directory|log[-_]destination|logging_collector|log_statement|log[-_]config|OLLAMA_DEBUG"
    r"|--verbose",
    re.IGNORECASE,
)
# Docker's own files and its socket, through which a container would reach every container's log.
# The one service given Docker's own log files, read-only: the log shipper, which sends them to the log destination
# (docs/adr/0032). It is given no socket of Docker.
READS_THE_LOG_FILES = "log-shipper"
DOCKERS_OWN_SOCKETS = ("/var/run/docker.sock", "/run/docker.sock")
DOCKERS_OWN = ("/var/lib/docker", "/var/run/docker.sock", "/run/docker.sock")

# The folders and files of the code that runs in an installation.
CODE = ("course_work", "migrations", "main.py")
# The only handler the code may give its logging: a stream, which is the container's output.
STREAM_HANDLER = "StreamHandler"
# The one file that configures logging from a file of settings: the migrations, from alembic.ini.
CONFIGURED_FROM_A_FILE = Path("migrations") / "env.py"


def _compose_is_missing() -> str | None:
    """Why the configuration cannot be rendered here, or None when it can."""
    if shutil.which("docker") is None:
        return "the Docker command is not installed"
    if subprocess.run(["docker", "compose", "version"], capture_output=True).returncode != 0:
        return "the Docker command has no Compose"
    return None


_missing = _compose_is_missing()
needs_compose = pytest.mark.skipif(
    _missing is not None, reason=f"The rendered configuration needs Docker Compose: {_missing}"
)

# The folder every project is rendered in, removed when the tests end.
_PROJECT_FOLDER = tempfile.TemporaryDirectory(prefix="wiki-log-inventory-")


@functools.cache
def _rendered(files: tuple[str, ...], settings: tuple[tuple[str, str], ...]) -> dict:
    # Only the settings given here decide, as the installation's production.env: not the developer's variables.
    environment = {
        name: value for name, value in os.environ.items() if not name.startswith(("WIKI_", "LOG_", "OLLAMA_"))
    }
    environment_file = Path(_PROJECT_FOLDER.name) / "production.env"
    environment_file.write_text("".join(f"{name}={value}\n" for name, value in settings), encoding="utf-8")
    command = ["docker", "compose", "--project-directory", _PROJECT_FOLDER.name, "--env-file", str(environment_file)]
    for file in files:
        command += ["-f", str(ROOT / file)]
    # Every profile, so that the containers run once and removed are read too.
    command += ["--profile", "*", "config", "--format", "json"]
    result = subprocess.run(command, cwd=ROOT, env=environment, capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def services_of(project: str, settings: dict[str, str] | None = None) -> dict[str, dict]:
    """The services Docker Compose resolves for the project, with the settings as its environment file."""
    return _rendered(PROJECTS[project], tuple(sorted((settings or {}).items())))["services"]


@pytest.fixture(params=sorted(PROJECTS))
def project(request) -> str:
    return request.param


def services_of_the_inventory() -> set[str]:
    """The services the inventory has a row for: the rows of its tables whose first cell is a name in backticks."""
    rows = re.findall(r"^\| `([a-z0-9-]+)` \|", INVENTORY.read_text(encoding="utf-8"), flags=re.MULTILINE)
    assert len(rows) == len(set(rows)), f"a service has two rows: {sorted(rows)}"
    return set(rows)


@needs_compose
def test_every_service_of_every_project_has_its_row_in_the_inventory_and_the_inventory_names_no_other() -> None:
    services = {name for project in PROJECTS for name in services_of(project)}
    assert services_of_the_inventory() == services


def test_the_inventory_names_the_wikis_own_records_and_where_logs_are_shipped() -> None:
    inventory = INVENTORY.read_text(encoding="utf-8")
    for named in ("`security_events`", "`question_records`", "| Usage |", "## Shipped to a separate system"):
        assert named in inventory, named


@needs_compose
def test_every_services_log_is_kept_by_docker_in_bounded_files_or_not_kept_at_all(project: str) -> None:
    for name, service in services_of(project).items():
        log = service.get("logging")
        # A service that names no logging takes the Docker daemon's default, which this project does not decide.
        assert log is not None, f"{name} names no logging"
        if name in WITHOUT_A_LOG:
            assert log == {"driver": "none"}, name
            continue
        assert log["driver"] in BOUNDED_DRIVERS, name
        assert log["options"] == DEFAULT_BOUNDS, name


@needs_compose
def test_the_bounds_of_a_log_are_changed_by_settings_of_the_environment_file() -> None:
    services = services_of("demonstration", {"LOG_MAX_SIZE": "3m", "LOG_MAX_FILES": "2"})
    for name, service in services.items():
        if name not in WITHOUT_A_LOG:
            assert service["logging"]["options"] == {"max-size": "3m", "max-file": "2"}, name


@needs_compose
def test_no_service_is_told_to_log_to_a_file_or_in_detail_or_is_given_dockers_own_files(project: str) -> None:
    for name, service in services_of(project).items():
        told = [*(service.get("command") or []), *(service.get("environment") or {})]
        # The wiki's own commands are scripts of this repository, read below; a third party's are arguments.
        # The wiki's own settings of the log destination (docs/adr/0032) are not PostgreSQL's `log_destination`.
        told = [word for word in told if not str(word).startswith("WIKI_LOG_DESTINATION_")]
        assert [word for word in told if TO_A_FILE_OR_IN_DETAIL.search(str(word))] == [], name
        for volume in service.get("volumes", []):
            source = str(volume.get("source", ""))
            if name == READS_THE_LOG_FILES:
                assert not source.startswith(DOCKERS_OWN_SOCKETS), name
                assert not source.startswith(DOCKERS_OWN) or volume.get("read_only") is True, name
            else:
                assert not source.startswith(DOCKERS_OWN), name


def test_the_code_gives_its_logging_no_handler_but_a_stream() -> None:
    files = [
        path
        for name in CODE
        for path in ([ROOT / name] if (ROOT / name).is_file() else sorted((ROOT / name).rglob("*.py")))
    ]
    assert files
    for path in files:
        source = path.read_text(encoding="utf-8")
        handlers = set(re.findall(r"\b[A-Z]\w*Handler\b", source)) - {STREAM_HANDLER}
        assert handlers == set(), f"{path.relative_to(ROOT)} names {sorted(handlers)}"
        assert "logging.handlers" not in source, path.relative_to(ROOT)
        if path.relative_to(ROOT) != CONFIGURED_FROM_A_FILE:
            assert not re.search(r"\b(fileConfig|dictConfig)\b", source), path.relative_to(ROOT)


def test_the_migrations_log_to_the_standard_error_alone() -> None:
    settings = configparser.RawConfigParser()
    settings.read(ROOT / "alembic.ini", encoding="utf-8")
    handlers = [section for section in settings.sections() if section.startswith("handler_")]
    assert handlers == ["handler_console"]
    assert settings["handler_console"]["class"] == STREAM_HANDLER
    assert settings["handler_console"]["args"] == "(sys.stderr,)"


def test_the_images_start_their_processes_with_no_logging_configuration_of_a_file() -> None:
    for dockerfile in ("Dockerfile", "frontend/Dockerfile"):
        for line in (ROOT / dockerfile).read_text(encoding="utf-8").splitlines():
            if line.startswith(("CMD", "ENTRYPOINT")):
                assert not TO_A_FILE_OR_IN_DETAIL.search(line), f"{dockerfile}: {line}"


def test_the_reverse_proxy_keeps_no_access_log_writes_to_no_file_and_leaves_link_tokens_out() -> None:
    lines = [line.strip() for line in (ROOT / "Caddyfile").read_text(encoding="utf-8").splitlines()]
    directives = [line for line in lines if line and not line.startswith("#")]
    # One `log`, the global one, which only says what is left out; a second would be a site's access log.
    assert [line for line in directives if line.split()[0] == "log"] == ["log {"]
    assert directives.index("log {") < directives.index("http:// {")
    assert not [line for line in directives if line.split()[0] == "output"]
    assert "replace token REDACTED" in directives
    assert "request>headers>Referer delete" in directives


class _Connection:
    """A stand-in for the superuser's connection: it keeps what it was asked, and whether inside a transaction."""

    def __init__(self) -> None:
        self.asked: list[tuple[bool, str]] = []
        self._inside = False

    def transaction(self) -> "_Connection":
        return self

    async def __aenter__(self) -> None:
        self._inside = True

    async def __aexit__(self, *error) -> None:
        self._inside = False

    async def fetchval(self, statement: str, *values) -> None:
        return None

    async def execute(self, statement: str) -> None:
        self.asked.append((self._inside, statement))


async def test_the_statement_that_holds_an_accounts_password_is_kept_out_of_the_databases_log() -> None:
    connection = _Connection()
    await database_accounts.create_accounts(connection, {"wiki_api": "the-password"})
    statements = [statement for _, statement in connection.asked]
    with_the_password = [index for index, statement in enumerate(statements) if "the-password" in statement]
    assert len(with_the_password) == 1
    at = with_the_password[0]
    # In one transaction with the settings that end with it, and right after them.
    assert connection.asked[at - 1] == (True, database_accounts.KEEP_THE_STATEMENT_OUT_OF_THE_LOG)
    assert connection.asked[at][0] is True
    for setting in ("log_min_error_statement = 'panic'", "log_statement = 'none'", "log_min_duration_statement = -1"):
        assert f"SET LOCAL {setting}" in database_accounts.KEEP_THE_STATEMENT_OUT_OF_THE_LOG


def test_the_worker_does_not_log_the_addresses_its_http_client_asks(monkeypatch) -> None:
    client = logging.getLogger("httpx")
    monkeypatch.setattr(client, "level", logging.NOTSET)
    monkeypatch.setattr(worker.asyncio, "run", lambda running: running.close())
    monkeypatch.setattr(worker.logging, "basicConfig", lambda **settings: None)
    worker.main()
    assert client.level == logging.WARNING
