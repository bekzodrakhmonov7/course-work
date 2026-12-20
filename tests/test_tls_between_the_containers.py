"""Between the containers of an installation every HTTP request is over TLS, the answering service checked by a
certificate of the installation's internal authority, and no service answers another container in plain HTTP
(ASVS 5.0.0 V12.3.3, docs/adr/0030).

Read, as tests/test_deployment.py reads its rules, from what Docker Compose resolves from the production file and its
overlays, from the two Caddyfiles and from the Makefile: nothing is started here. The certificates are written into a
temporary folder by the installation's own script, which needs the openssl command.
tests/test_tls_between_the_containers_live.py asks a running front.
"""

import functools
import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

PRODUCTION = "compose.production.yaml"
# Every project of an installation: the production file alone and under each of its overlays.
PROJECTS: dict[str, tuple[str, ...]] = {
    "production": (PRODUCTION,),
    "demonstration": (PRODUCTION, "compose.demo.yaml"),
    "test build": (PRODUCTION, "compose.demo.yaml", "compose.test.yaml"),
    "the GPU to all three": (PRODUCTION, "compose.gpu.yaml"),
    "the GPU to the runtime alone": (PRODUCTION, "compose.gpu-runtime.yaml"),
}

# The services another container reaches over HTTP, each with the names it is reached by.
REACHED_OVER_HTTP: dict[str, set[str]] = {
    "api": {"api-for-proxy", "api"},
    "web": {"web"},
    "ollama": {"ollama"},
    "reranking": {"reranking"},
    "checking": {"checking"},
}
# Those that speak only plain HTTP, each with the port it listens on, on its loopback address, behind its TLS front.
BEHIND_A_TLS_FRONT: dict[str, str] = {"web": "3000", "ollama": "11434", "reranking": "80", "checking": "80"}
# The services that call another over HTTP, and so are given the internal authority's certificate to check it by.
CALL_A_SERVICE = {"proxy", "api", "worker"}
# The container that puts the front into the volume the four mount.
PUTS_THE_TLS_FRONT = "tls-front"
AUTHORITY = "internal_ca"

needs_compose = pytest.mark.skipif(
    shutil.which("docker") is None
    or subprocess.run(["docker", "compose", "version"], capture_output=True).returncode != 0,
    reason="The rendered configuration needs Docker Compose",
)
needs_openssl = pytest.mark.skipif(shutil.which("openssl") is None, reason="The certificates need the openssl command")
needs_make = pytest.mark.skipif(shutil.which("make") is None, reason="The Makefile's commands need make")


@functools.cache
def render(*files: str) -> dict:
    """What Docker Compose resolves from the files, every profile included, with no setting of the developer's."""
    environment = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("WIKI_") and not name.endswith(("_MEMORY", "_CPUS", "_PIDS", "_SUBNET", "_IMAGE"))
    }
    command = ["docker", "compose", "--project-directory", str(ROOT / "tests"), "--env-file", os.devnull]
    for file in files:
        command += ["-f", str(ROOT / file)]
    command += ["--profile", "*", "config", "--format", "json"]
    result = subprocess.run(command, cwd=ROOT, env=environment, capture_output=True, text=True, encoding="utf-8")
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.fixture(params=sorted(PROJECTS))
def configuration(request) -> dict:
    return render(*PROJECTS[request.param])


def secrets_of(service: dict) -> dict[str, str]:
    """The secrets a service is given: the name each has in its container, and the secret it is."""
    return {
        Path(secret.get("target", secret["source"])).name: secret["source"] for secret in service.get("secrets", [])
    }


def text_of(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


def without_comments(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not line.lstrip().startswith("#"))


# ---------- the certificates each service is given ----------


@needs_compose
def test_each_service_reached_over_http_is_given_its_own_certificate_and_key(configuration: dict) -> None:
    for name in REACHED_OVER_HTTP:
        given = set(secrets_of(configuration["services"][name]).values())

        assert {f"internal_{name}_certificate", f"internal_{name}_key"} <= given, name
        # No service holds another's key.
        assert {secret for secret in given if secret.endswith("_key")} == {f"internal_{name}_key"}, name
        assert configuration["secrets"][f"internal_{name}_certificate"]["file"].endswith(f"secrets/internal_{name}.crt")
        assert configuration["secrets"][f"internal_{name}_key"]["file"].endswith(f"secrets/internal_{name}.key")


@needs_compose
def test_exactly_the_services_that_call_another_are_given_the_authoritys_certificate(configuration: dict) -> None:
    given = {name for name, service in configuration["services"].items() if AUTHORITY in secrets_of(service).values()}

    assert given == CALL_A_SERVICE
    assert configuration["secrets"][AUTHORITY]["file"].endswith("secrets/internal_ca.crt")


@needs_compose
def test_the_authoritys_key_is_given_to_no_container(configuration: dict) -> None:
    assert not [name for name, secret in configuration["secrets"].items() if secret["file"].endswith("internal_ca.key")]
    assert "internal_ca.key" not in json.dumps(configuration["services"])


# ---------- the services behind a TLS front ----------


@needs_compose
def test_each_service_that_speaks_only_plain_http_starts_behind_its_tls_front(configuration: dict) -> None:
    services = configuration["services"]
    for name, port in BEHIND_A_TLS_FRONT.items():
        service = services[name]

        # It is started by the script that starts the front beside it, told the service's port.
        assert service["entrypoint"][:2] == ["/tls-front/behind-tls.sh", port], name
        # The front is given the service's certificate and key under the names its Caddyfile reads.
        assert secrets_of(service) == {
            "internal_certificate": f"internal_{name}_certificate",
            "internal_key": f"internal_{name}_key",
        }, name
        # The front comes from the volume, read-only, once the container that puts it there has ended well.
        [mount] = [volume for volume in service["volumes"] if volume["source"] == PUTS_THE_TLS_FRONT]
        assert (mount["target"], mount.get("read_only")) == ("/tls-front", True), name
        waited_for = service["depends_on"][PUTS_THE_TLS_FRONT]
        assert (waited_for["condition"], waited_for.get("restart")) == ("service_completed_successfully", True), name
        assert not service.get("ports"), name


@needs_compose
def test_each_service_behind_a_tls_front_listens_on_its_loopback_address_only(configuration: dict) -> None:
    services = configuration["services"]

    # The web client's server and the runtime are told where to listen by a setting, a TEI service on its command.
    assert services["web"]["environment"]["HOSTNAME"] == "127.0.0.1"
    assert services["web"]["entrypoint"][2:] == ["node", "server.js"]
    assert services["ollama"]["environment"]["OLLAMA_HOST"] == "127.0.0.1:11434"
    assert services["ollama"]["entrypoint"][2:] == ["ollama", "serve"]
    for name in ("reranking", "checking"):
        started_as = services[name]["entrypoint"][2:]
        assert started_as[-2:] == ["--hostname", "127.0.0.1"], name
        # Whichever of TEI's images it is: the service itself, or the script that chooses its build for the GPU.
        assert "/entrypoint.sh" in started_as[2] and "text-embeddings-router" in started_as[2], name
        assert "--hostname" not in services[name]["command"], name
        assert "--port" not in services[name]["command"] and "PORT" not in services[name]["environment"], name
    # Nothing tells one of them to listen anywhere else.
    for name in BEHIND_A_TLS_FRONT:
        assert "0.0.0.0" not in json.dumps(services[name]), name


@needs_compose
def test_the_front_is_put_into_its_volume_by_a_container_of_the_reverse_proxys_image_on_no_network(
    configuration: dict,
) -> None:
    services = configuration["services"]
    putting = services[PUTS_THE_TLS_FRONT]

    # The front is the reverse proxy's own program, at the version the reverse proxy runs.
    assert putting["image"] == services["proxy"]["image"]
    assert putting.get("network_mode") == "none" and not putting.get("networks")
    assert putting.get("restart", "no") == "no"
    assert not putting.get("secrets") and not putting.get("ports")
    mounts = {
        volume["target"]: (volume["type"], volume["source"], bool(volume.get("read_only")))
        for volume in putting["volumes"]
    }
    assert mounts == {
        "/source": ("bind", str(ROOT / "tests" / "tls-front"), True),
        "/tls-front": ("volume", PUTS_THE_TLS_FRONT, False),
    }
    # Only it writes the volume, and only the four services behind a front read it.
    mounting = {
        name
        for name, service in services.items()
        if any(volume.get("source") == PUTS_THE_TLS_FRONT for volume in service.get("volumes") or [])
    }
    assert mounting == {PUTS_THE_TLS_FRONT, *BEHIND_A_TLS_FRONT}


def test_the_front_answers_over_tls_only_and_asks_the_service_on_the_loopback_address() -> None:
    front = without_comments(text_of("tls-front/Caddyfile"))

    # One address, TLS with the service's certificate; nothing in plain HTTP and no certificate of its own making.
    assert re.findall(r"^(\S.*) \{$", front, flags=re.M) == [":443"]
    assert "tls /run/secrets/internal_certificate /run/secrets/internal_key" in front
    assert "auto_https off" in front
    assert "http://" not in front and ":80" not in front
    assert re.findall(r"reverse_proxy (\S+)", front) == ["127.0.0.1:{$SERVICE_PORT}"]


# Stands in for the front's program beside the script: keeps what it was told and its process number, then stays, or
# ends at once where the test left the file `front-ends`.
FRONT_STAND_IN = """#!/bin/sh
echo "$* port=$SERVICE_PORT host=$SERVICE_HOST" > "$KEPT/front"
echo $$ > "$KEPT/front-process"
[ ! -e "$KEPT/front-ends" ] || { sleep 1; exit 3; }
exec sleep 60
"""


def behind_the_front(folder: Path, *service: str, host: str | None = None) -> subprocess.CompletedProcess:
    """`behind-tls.sh` run in `folder` with a stand-in for the front's program, for the service's command."""
    for name in ("behind-tls.sh", "Caddyfile"):
        shutil.copy(ROOT / "tls-front" / name, folder / name)
    (folder / "caddy").write_text(FRONT_STAND_IN, encoding="utf-8")
    (folder / "caddy").chmod(0o755)
    environment = {"PATH": os.environ["PATH"], "KEPT": str(folder)} | ({"SERVICE_HOST": host} if host else {})
    return subprocess.run(
        ["sh", str(folder / "behind-tls.sh"), "8080", *service],
        env=environment, capture_output=True, text=True, encoding="utf-8", timeout=30,
    )  # fmt: skip


def runs(process: str) -> bool:
    try:
        os.kill(int(process), 0)
    except ProcessLookupError:
        return False
    return True


def test_when_the_service_ends_its_front_is_ended_and_the_container_ends_as_the_service_did(tmp_path: Path) -> None:
    ended = behind_the_front(tmp_path, "sh", "-c", "sleep 2; exit 7")

    assert ended.returncode == 7
    # The front was started from beside the script, with its Caddyfile, told the service's port and, with no name
    # set for it, to ask the service under the name the request names.
    said = (tmp_path / "front").read_text(encoding="utf-8").strip()
    assert said == f"run --config {tmp_path}/Caddyfile --adapter caddyfile port=8080 host={{host}}"
    assert not runs((tmp_path / "front-process").read_text(encoding="utf-8"))


def test_when_the_front_ends_the_service_is_ended_too(tmp_path: Path) -> None:
    (tmp_path / "front-ends").touch()

    ended = behind_the_front(tmp_path, "sh", "-c", 'echo $$ > "$KEPT/service-process"; exec sleep 60', host="localhost")

    # The service never stays without its front: the container ends, and Docker starts both again.
    assert ended.returncode != 0
    assert not runs((tmp_path / "service-process").read_text(encoding="utf-8"))
    assert (tmp_path / "front").read_text(encoding="utf-8").strip().endswith("port=8080 host=localhost")


# ---------- the API ----------


@needs_compose
def test_the_api_answers_over_tls_with_its_own_certificate_and_checks_itself_over_tls(configuration: dict) -> None:
    api = configuration["services"]["api"]

    given = secrets_of(api)
    assert api["environment"]["UVICORN_SSL_CERTFILE"] == "/run/secrets/internal_api_certificate"
    assert api["environment"]["UVICORN_SSL_KEYFILE"] == "/run/secrets/internal_api_key"
    assert given["internal_api_certificate"] == "internal_api_certificate"
    assert given["internal_api_key"] == "internal_api_key"
    # Its own check asks it over TLS and believes the internal authority alone.
    check = " ".join(api["healthcheck"]["test"])
    assert "https://127.0.0.1:8000/health" in check and "http://" not in check
    assert "create_default_context(cafile='/run/secrets/internal_ca')" in check
    # No command of the Compose file starts the API another way: the image's own command is the one run.
    assert not api.get("command") and not api.get("entrypoint")


@needs_compose
def test_the_api_and_the_worker_check_the_providers_by_the_internal_authority(configuration: dict) -> None:
    for name in ("api", "worker"):
        service = configuration["services"][name]

        assert service["environment"]["WIKI_INTERNAL_CA_FILE"] == "/run/secrets/internal_ca", name
        assert secrets_of(service)[AUTHORITY] == AUTHORITY, name


# ---------- the reverse proxy ----------


def test_the_reverse_proxy_reaches_the_api_and_the_web_client_over_tls_checked_by_the_internal_authority() -> None:
    proxy = without_comments(text_of("Caddyfile"))

    upstreams = re.findall(r"reverse_proxy (\S+) \{\n((?:.*\n)*?)\t*\}", proxy)
    assert {upstream for upstream, _ in upstreams} == {"https://api-for-proxy:8000", "https://web"}
    assert len(re.findall(r"reverse_proxy ", proxy)) == len(upstreams)
    for upstream, settings in upstreams:
        assert "import over-internal-tls" in settings, upstream
    [trusted] = re.findall(r"\(over-internal-tls\) \{\n\ttransport http \{\n\t\t(.*)\n\t\}\n\}", proxy)
    assert trusted == "tls_trust_pool file /run/secrets/internal_ca"


@pytest.mark.parametrize("file", ["Caddyfile", "tls-front/Caddyfile"])
def test_no_caddyfile_switches_the_check_of_a_certificate_off(file: str) -> None:
    assert "tls_insecure_skip_verify" not in text_of(file)


# ---------- no address between the containers is a plain one ----------


@needs_compose
def test_no_container_is_told_a_plain_http_address_of_another(configuration: dict) -> None:
    names = set(configuration["services"]) | {"api-for-proxy"}
    told = json.dumps(configuration["services"])

    assert [address for address in re.findall(r"http://([\w.-]+)", told) if address in names] == []
    # The runtime whose default models are fetched is named by its TLS address.
    assert configuration["services"]["default-models"]["command"][-2:] == ["--local-runtime", "https://ollama"]


def test_the_operator_is_told_the_tls_addresses_of_the_providers() -> None:
    for file in ("providers.example.toml", "production.env.example", "Makefile"):
        told = text_of(file)

        for plain in ("http://ollama", "http://reranking", "http://checking"):
            assert plain not in told, f"{file}: {plain}"
    for address in ("https://ollama", "https://reranking", "https://checking"):
        assert address in text_of("providers.example.toml"), address
        assert address in text_of("README.md"), address


# ---------- the internal authority and its certificates ----------


def certificates_written(folder: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["sh", str(ROOT / "internal-certificates.sh"), str(folder)], capture_output=True, text=True, encoding="utf-8"
    )


def openssl(*arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(["openssl", *arguments], capture_output=True, text=True, encoding="utf-8")


def held(folder: Path) -> dict[str, bytes]:
    return {file.name: file.read_bytes() for file in sorted(folder.iterdir())}


@pytest.fixture
def secrets(tmp_path: Path) -> Path:
    folder = tmp_path / "secrets"
    written = certificates_written(folder)
    assert written.returncode == 0, written.stderr
    return folder


@needs_openssl
def test_the_script_writes_the_authority_and_a_certificate_for_each_service_under_its_names(secrets: Path) -> None:
    assert set(held(secrets)) == {"internal_ca.crt", "internal_ca.key"} | {
        f"internal_{name}.{part}" for name in REACHED_OVER_HTTP for part in ("crt", "key")
    }
    authority = str(secrets / "internal_ca.crt")
    for name, reached_by in REACHED_OVER_HTTP.items():
        certificate = str(secrets / f"internal_{name}.crt")
        # Issued by the authority, for a server, and for each name the service is reached by.
        for reached in reached_by:
            checked = openssl(
                "verify", "-CAfile", authority, "-purpose", "sslserver", "-verify_hostname", reached, certificate
            )
            assert checked.returncode == 0, f"{name} as {reached}: {checked.stderr}"
        # For no other service's name.
        for other in set(REACHED_OVER_HTTP) - {name} - reached_by:
            assert openssl("verify", "-CAfile", authority, "-verify_hostname", other, certificate).returncode != 0, name
        # It is no authority itself, and its key is its own.
        shown = openssl("x509", "-in", certificate, "-noout", "-text").stdout
        assert "CA:FALSE" in shown, name
        of_certificate = openssl("x509", "-in", certificate, "-noout", "-pubkey").stdout
        of_key = openssl("pkey", "-in", str(secrets / f"internal_{name}.key"), "-pubout").stdout
        assert of_certificate == of_key != "", name
    # The API's container checks itself at its loopback address.
    checked = openssl("verify", "-CAfile", authority, "-verify_ip", "127.0.0.1", str(secrets / "internal_api.crt"))
    assert checked.returncode == 0, checked.stderr


@needs_openssl
def test_the_folder_is_the_operators_alone_and_so_is_the_authoritys_key(secrets: Path) -> None:
    assert stat.S_IMODE(secrets.stat().st_mode) == 0o700
    assert stat.S_IMODE((secrets / "internal_ca.key").stat().st_mode) == 0o400
    # A container is handed a file itself and does not run as the operator: the others are readable inside the folder.
    for name in set(held(secrets)) - {"internal_ca.key"}:
        assert stat.S_IMODE((secrets / name).stat().st_mode) == 0o444, name


@needs_openssl
def test_a_second_run_overwrites_nothing_and_writes_only_what_is_missing(secrets: Path) -> None:
    before = held(secrets)

    again = certificates_written(secrets)

    assert again.returncode == 0, again.stderr
    assert held(secrets) == before
    assert "written" not in again.stdout
    # A certificate is renewed by deleting its two files: only they are written anew, by the same authority.
    (secrets / "internal_web.crt").unlink()
    (secrets / "internal_web.key").unlink()
    renewed = certificates_written(secrets)
    assert renewed.returncode == 0, renewed.stderr
    after = held(secrets)
    assert {name for name in after if after[name] != before[name]} == {"internal_web.crt", "internal_web.key"}
    checked = openssl("verify", "-CAfile", str(secrets / "internal_ca.crt"), str(secrets / "internal_web.crt"))
    assert checked.returncode == 0, checked.stderr


@needs_openssl
@pytest.mark.parametrize(
    ("removed", "named"),
    [
        ("internal_ca.key", "internal_ca.key"),
        ("internal_ca.crt", "internal_ca.crt"),
        ("internal_api.key", "internal_api.key"),
    ],
)
def test_half_of_a_pair_is_refused_and_nothing_is_written(secrets: Path, removed: str, named: str) -> None:
    (secrets / removed).unlink()
    before = held(secrets)

    refused = certificates_written(secrets)

    assert refused.returncode != 0
    assert named in refused.stderr
    assert held(secrets) == before


@needs_openssl
def test_a_certificate_of_another_authority_is_refused(secrets: Path, tmp_path: Path) -> None:
    other = tmp_path / "other"
    assert certificates_written(other).returncode == 0
    for part in ("crt", "key"):
        (secrets / f"internal_ollama.{part}").unlink()
        shutil.copy(other / f"internal_ollama.{part}", secrets / f"internal_ollama.{part}")

    refused = certificates_written(secrets)

    assert refused.returncode != 0
    assert "internal_ollama.crt was not issued by" in refused.stderr


# ---------- the Makefile ----------


def make(*arguments: str) -> subprocess.CompletedProcess:
    environment = {name: value for name, value in os.environ.items() if name not in ("GPU", "MAKEFLAGS")}
    return subprocess.run(
        ["make", *arguments], cwd=ROOT, env=environment, capture_output=True, text=True, encoding="utf-8"
    )


@needs_make
@pytest.mark.parametrize("command", ["secrets", "upgrade"])
def test_make_writes_the_certificates_with_the_secrets_and_before_an_upgrade_starts_anything(command: str) -> None:
    would_run = make("--dry-run", command, "ENV_FILE=production.env.example").stdout

    writing = would_run.index('sh internal-certificates.sh "secrets"')
    if command == "upgrade":
        # An installation made before the certificates is given them before its files are looked for.
        assert writing < would_run.index("for name in ") < would_run.index("docker compose")


@needs_make
@needs_openssl
def test_no_command_starts_a_container_while_a_certificate_or_a_key_is_missing(tmp_path: Path) -> None:
    secrets = tmp_path / "secrets"
    # The providers file is named by the environment file, so only the secret files are looked for.
    (tmp_path / "production.env").write_text("WIKI_PROVIDERS_FILE=./providers.toml\n", encoding="utf-8")
    files = ("files", f"SECRETS={secrets}", f"ENV_FILE={tmp_path / 'production.env'}")
    written = make("secrets", *files[1:])
    assert written.returncode == 0, written.stderr
    assert make(*files).returncode == 0

    for missing in ("internal_ca.crt", "internal_web.key", "internal_checking.crt"):
        kept = (secrets / missing).read_bytes()
        (secrets / missing).unlink()

        refused = make(*files)

        assert refused.returncode != 0, missing
        assert f"{secrets / missing} is missing" in refused.stderr and "make secrets" in refused.stderr, missing
        (secrets / missing).write_bytes(kept)
