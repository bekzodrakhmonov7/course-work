"""The wiki's clients of providers believe the installation's internal authority where one is named, check every
certificate, and never fall back to plain HTTP (ASVS 5.0.0 V12.3.3, docs/adr/0030).

A TEI service is played here by a server of this process that answers over TLS only, with a certificate the
installation's own script (`internal-certificates.sh`) issues for the address 127.0.0.1; the tests that reach it are
skipped without the openssl command. The addresses an installation registered before are moved by migration
0071_internal_tls.
"""

import json
import shutil
import ssl
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from course_work.config import get_settings
from course_work.services.ai import factory, internal_authority
from course_work.services.ai.providers import Model, Provider
from course_work.services.ai.serving import ModelAsker
from course_work.services.ai.tei import ModelUnreachable, RerankingClient

ROOT = Path(__file__).resolve().parent.parent

needs_openssl = pytest.mark.skipif(shutil.which("openssl") is None, reason="The certificates need the openssl command")


def certificates(folder: Path) -> Path:
    written = subprocess.run(
        ["sh", str(ROOT / "internal-certificates.sh"), str(folder)], capture_output=True, text=True
    )
    assert written.returncode == 0, written.stderr
    return folder


@pytest.fixture
def installation(monkeypatch):
    """Names the internal authority's certificate to the wiki, or no authority with None."""

    def name(file: Path | None) -> None:
        if file is None:
            monkeypatch.delenv("WIKI_INTERNAL_CA_FILE", raising=False)
        else:
            monkeypatch.setenv("WIKI_INTERNAL_CA_FILE", str(file))
        get_settings.cache_clear()

    name(None)
    yield name
    monkeypatch.undo()
    get_settings.cache_clear()


class _Tei(BaseHTTPRequestHandler):
    """Answers as a TEI service does on the routes the wiki asks."""

    def _answer(self, body: object) -> None:
        sent = json.dumps(body).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(sent)))
        self.end_headers()
        self.wfile.write(sent)

    def do_GET(self) -> None:
        self._answer({"model_id": "bge"})

    def do_POST(self) -> None:
        asked = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self._answer([{"index": index, "score": 0.25} for index in range(len(asked["texts"]))])

    def log_message(self, *_: object) -> None:
        pass


@pytest.fixture
def service(tmp_path):
    """A service that answers at 127.0.0.1 over TLS only, as the API's certificate allows: its port, and the folder of
    the secret files its certificate is in."""
    secrets = certificates(tmp_path / "secrets")
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Tei)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(secrets / "internal_api.crt", secrets / "internal_api.key")
    server.socket = context.wrap_socket(server.socket, server_side=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_port, secrets
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_without_an_internal_authority_named_only_the_public_authorities_are_believed(installation):
    installation(None)

    assert internal_authority.verification() is True


def test_an_internal_authority_named_and_missing_is_refused_by_its_files_name(installation, tmp_path):
    installation(tmp_path / "no-such.crt")

    with pytest.raises(internal_authority.InternalAuthorityUnreadable) as refused:
        internal_authority.verification()

    assert str(tmp_path / "no-such.crt") in str(refused.value)
    assert "WIKI_INTERNAL_CA_FILE" in str(refused.value)


def test_a_file_that_is_no_certificate_is_refused_as_the_internal_authority(installation, tmp_path):
    (tmp_path / "authority.crt").write_text("not a certificate\n", encoding="utf-8")
    installation(tmp_path / "authority.crt")

    with pytest.raises(internal_authority.InternalAuthorityUnreadable):
        internal_authority.verification()


@needs_openssl
def test_the_internal_authority_is_believed_beside_the_public_ones_and_every_certificate_is_checked(
    installation, tmp_path
):
    installation(certificates(tmp_path / "secrets") / "internal_ca.crt")

    context = internal_authority.verification()

    assert context.verify_mode is ssl.CERT_REQUIRED and context.check_hostname is True
    subjects = {
        dict(pair[0] for pair in authority["subject"]).get("commonName") for authority in context.get_ca_certs()
    }
    assert "Wiki internal authority" in subjects
    # The public authorities stay: a cloud provider is checked as before.
    assert len(subjects) > 50


@needs_openssl
async def test_the_reranking_client_reaches_a_service_over_tls_by_the_internal_authority(installation, service):
    port, secrets = service
    installation(secrets / "internal_ca.crt")

    scores = await RerankingClient(f"https://127.0.0.1:{port}", "bge").scores("How long?", ["a", "b"])

    assert scores == [0.25, 0.25]


@needs_openssl
async def test_a_service_whose_authority_the_wiki_was_not_named_is_not_believed(installation, service):
    port, _ = service
    installation(None)

    with pytest.raises(ModelUnreachable) as refused:
        await RerankingClient(f"https://127.0.0.1:{port}", "bge").scores("How long?", ["a"])

    assert "CERTIFICATE_VERIFY_FAILED" in str(refused.value)


@needs_openssl
async def test_a_service_of_another_authority_is_not_believed(installation, service, tmp_path):
    port, _ = service
    installation(certificates(tmp_path / "another") / "internal_ca.crt")

    with pytest.raises(ModelUnreachable) as refused:
        await RerankingClient(f"https://127.0.0.1:{port}", "bge").scores("How long?", ["a"])

    assert "CERTIFICATE_VERIFY_FAILED" in str(refused.value)


@needs_openssl
async def test_a_service_is_not_believed_under_a_name_its_certificate_does_not_hold(installation, service):
    port, secrets = service
    installation(secrets / "internal_ca.crt")

    # The same server, asked under a name the API's certificate was not issued for.
    with pytest.raises(ModelUnreachable) as refused:
        await RerankingClient(f"https://localhost:{port}", "bge").scores("How long?", ["a"])

    assert "CERTIFICATE_VERIFY_FAILED" in str(refused.value)


@needs_openssl
async def test_a_plain_address_of_a_service_that_answers_over_tls_gets_no_answer_and_no_other_is_tried(
    installation, service
):
    port, secrets = service
    installation(secrets / "internal_ca.crt")

    with pytest.raises(ModelUnreachable):
        await RerankingClient(f"http://127.0.0.1:{port}", "bge").scores("How long?", ["a"])


@needs_openssl
async def test_a_provider_is_asked_whether_it_serves_a_model_over_tls_by_the_internal_authority(installation, service):
    port, secrets = service
    provider = Provider("reranking", "tei", f"https://127.0.0.1:{port}", "on_premises", ())

    installation(secrets / "internal_ca.crt")
    assert await ModelAsker().warning(provider, "bge", None) is None

    installation(None)
    assert "could not be asked" in await ModelAsker().warning(provider, "bge", None)


@needs_openssl
def test_the_clients_of_a_local_runtime_are_given_the_internal_authority(installation, tmp_path, monkeypatch):
    built = []
    monkeypatch.setattr(factory, "_resolve_class", lambda path: lambda **kwargs: built.append(kwargs) or kwargs)
    models = (Model("answering", "answering", default=True), Model("embedding", "embedding", 16, default=True))

    installation(None)
    without = Provider("runtime without an authority", "ollama", "http://127.0.0.1:11434", "on_premises", models)
    factory.build_client(without, "answering", factory.Use.answering)
    factory.build_client(without, "embedding", factory.Use.embedding)
    installation(certificates(tmp_path / "secrets") / "internal_ca.crt")
    runtime = Provider("runtime", "ollama", "https://ollama", "on_premises", models)
    factory.build_client(runtime, "answering", factory.Use.answering)
    factory.build_client(runtime, "embedding", factory.Use.embedding)
    # A cloud provider's client is built as before: its library checks it by the public authorities.
    cloud = Provider("cloud", "openai", None, "cloud", (Model("gpt", "answering"),), key="a key")
    factory.build_client(cloud, "gpt", factory.Use.answering)

    assert ["client_kwargs" in kwargs for kwargs in built] == [False, False, True, True, False]
    for kwargs in built[2:4]:
        assert kwargs["client_kwargs"] == {"verify": internal_authority.verification()}
        assert kwargs["base_url"] == "https://ollama"


# ---------- the addresses registered before ----------

REGISTERED_BEFORE = {
    # The installation's own providers, as README told the operator to register them.
    "runtime": ("ollama", "http://ollama:11434"),
    "reranking": ("tei", "http://reranking:80"),
    "checking": ("tei", "http://checking:80/"),
    # Any other provider: on another server, a cloud one, or one with no address.
    "another server": ("ollama", "http://ollama.example.internal:11434"),
    "development": ("ollama", "http://127.0.0.1:11434"),
    "cloud": ("openai", "https://api.openai.com/v1"),
    "its kind's address": ("anthropic", None),
}


async def test_the_installations_own_providers_registered_at_their_plain_addresses_are_moved_to_the_tls_ones(
    empty_schema,
):
    def addresses(connection) -> dict[str, str | None]:
        return dict(connection.execute(text("SELECT name, address FROM providers")).all())

    def migrate(connection):
        config = Config("alembic.ini")
        config.attributes["connection"] = connection
        command.upgrade(config, "0070")
        for name, (kind, address) in REGISTERED_BEFORE.items():
            connection.execute(
                text(
                    "INSERT INTO providers (name, kind, address, location) VALUES (:name, :kind, :address, :location)"
                ),
                {
                    "name": name,
                    "kind": kind,
                    "address": address,
                    "location": "cloud" if kind != "ollama" and kind != "tei" else "on_premises",
                },
            )
        command.upgrade(config, "0071_internal_tls")
        upgraded = addresses(connection)
        command.downgrade(config, "0070")
        return upgraded, addresses(connection)

    async with empty_schema.begin() as connection:
        upgraded, undone = await connection.run_sync(migrate)

    unchanged = {name: address for name, (_, address) in REGISTERED_BEFORE.items()}
    assert upgraded == unchanged | {
        "runtime": "https://ollama",
        "reranking": "https://reranking",
        "checking": "https://checking",
    }
    # Undone, each is the plain address again, as README named it.
    assert undone == unchanged | {"checking": "http://checking:80"}
