"""The rules of the deployment, read from what Docker Compose resolves from the production file.

Nothing is started: `docker compose config` needs the Docker command and no running daemon. Where the command is
absent every test here is skipped, with that reason.

To put another project under the same rules (the production file with an overlay), add it to PROJECTS; what it adds
beside the production project goes into the tables below under the service's name. A service met in a project and
named in no table is held to the strictest rule: no published port, the internal network only, the rules of the
wiki's own containers, no secret.

The Makefile's commands for the GPU are read the same way: make says what it would run, or runs with stand-ins for
Docker and for the runtime's command, so no container is reached. So is the line the README gives the development
project in place of such a command.
"""

import functools
import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import serialization
import yaml

ROOT = Path(__file__).resolve().parent.parent

PRODUCTION = "compose.production.yaml"
DEVELOPMENT = "compose.development.yaml"
# An overlay on the production file: the demonstration, which adds a mail catcher.
DEMONSTRATION = "compose.demo.yaml"
# An overlay on the demonstration: the test build, whose API and worker take the settings for tests only.
TEST_BUILD = "compose.test.yaml"
# An overlay on the production or the development file: the machine's GPUs to the local model runtime and to the
# reranking and checking services.
GPU_TO_ALL_THREE = "compose.gpu.yaml"
# An overlay on either too: the GPUs to the local model runtime alone, with its settings for a GPU of 8 GB.
GPU_TO_THE_RUNTIME = "compose.gpu-runtime.yaml"

# Every project the rules are asked of: its name here, and the files Docker Compose is given, in order.
PROJECTS: dict[str, tuple[str, ...]] = {
    "production": (PRODUCTION,),
    "demonstration": (PRODUCTION, DEMONSTRATION),
    "test build": (PRODUCTION, DEMONSTRATION, TEST_BUILD),
    "the GPU to all three": (PRODUCTION, GPU_TO_ALL_THREE),
    "the GPU to the runtime alone": (PRODUCTION, GPU_TO_THE_RUNTIME),
}

# The ports reachable from outside a container, by project and service: (the machine's address, the port). An empty
# address is every address of the machine.
PUBLISHED: dict[str, dict[str, set[tuple[str, str]]]] = {
    "production": {"proxy": {("", "80"), ("", "443")}},
    # One port more: the mail catcher's screen, on the machine's own address only.
    "demonstration": {"proxy": {("", "80"), ("", "443")}, "mailpit": {("127.0.0.1", "8025")}},
    "test build": {"proxy": {("", "80"), ("", "443")}, "mailpit": {("127.0.0.1", "8025")}},
    # Giving the GPU publishes nothing more.
    "the GPU to all three": {"proxy": {("", "80"), ("", "443")}},
    "the GPU to the runtime alone": {"proxy": {("", "80"), ("", "443")}},
}

# The only services that may be on a network with a way out.
WITH_A_WAY_OUT = {"proxy", "api", "worker"}
# What a project adds to them. Docker publishes no port of a container that is on internal networks only, so the
# mail catcher, whose screen is published, is on a network with a way out too.
ALSO_WITH_A_WAY_OUT: dict[str, set[str]] = {"demonstration": {"mailpit"}, "test build": {"mailpit"}}
# The container that fetches the local models (`make models`) has a way out too, and may only because it is run once
# and removed, away from every other container: the runtime that stays is on the internal network alone.
FETCHES_THE_MODELS = "models"
# So does the container that fetches the models of the two TEI services, the reranking model's and the checking
# model's, for the same reason.
FETCHES_THE_TEI_MODELS = "tei-models"
TEI_SERVICES = ("reranking", "checking")
# The container that puts the TLS front of the services that speak only plain HTTP into the volume they mount
# (docs/adr/0030, tests/test_tls_between_the_containers.py): started with the wiki and ended at once, on no network.
PUTS_THE_TLS_FRONT = "tls-front"

# The malware scanner (docs/adr/0031), and the container that keeps its signatures current: the one long-running
# service that is not on the internal network, alone on a network of its own with a way out, as the fetching of the
# models is. Neither is named among the third-party containers below: both keep the rules of the wiki's own.
MALWARE_SCANNER = "clamav"
FETCHES_THE_SIGNATURES = "signatures"
# The log shipper (docs/adr/0032), started only where a log destination is named: it sends the containers' process
# logs there, so it has a way out too, on a network it is alone on.
LOG_SHIPPER = "log-shipper"
# The folder of the log destination's files: the authority, and the wiki's client certificate and key.
LOG_DESTINATION = "log_destination"
# The network the reverse proxy reaches the API on.
BETWEEN_THE_PROXY_AND_THE_API = "proxy-api"

# Containers of images the wiki does not build run as their images ship them: of the container rules only the limits
# and "may not gain privileges" are asked of them. Every other service is the wiki's own.
THIRD_PARTY = {"proxy", "postgres", "ollama", "models", "mailpit", LOG_SHIPPER, *TEI_SERVICES, PUTS_THE_TLS_FRONT}
# The wiki's own containers that run as root: the fetching of the TEI models writes the volume TEI reads, which is
# root's. The other rules hold for it.
OWN_AS_ROOT = {FETCHES_THE_TEI_MODELS}

# Exactly the secrets each service is given; a service not named here is given none.
SECRETS: dict[str, set[str]] = {
    # Beside its own, each service that answers over HTTP is given its certificate and key, and each that calls one
    # the internal authority's certificate (docs/adr/0030).
    "api": {
        "data_keys", "database_url_api", "provider_keys", "postgres_certificate",
        "internal_ca", "internal_api_certificate", "internal_api_key",
    },
    "worker": {
        "data_keys", "database_url_worker", "database_url_expirer", "provider_keys", "postgres_certificate", "internal_ca",
        LOG_DESTINATION,
    },
    # The worker sends the security events to the log destination; the log shipper, the process logs.
    LOG_SHIPPER: {LOG_DESTINATION},
    "proxy": {"internal_ca"},
    "web": {"internal_web_certificate", "internal_web_key"},
    "ollama": {"internal_ollama_certificate", "internal_ollama_key"},
    "reranking": {"internal_reranking_certificate", "internal_reranking_key"},
    "checking": {"internal_checking_certificate", "internal_checking_key"},
    "postgres": {"postgres_password", "postgres_certificate", "postgres_key"},
    "accounts": {
        "database_url_superuser",
        "database_url_owner",
        "database_url_api",
        "database_url_worker",
        "database_url_expirer",
        "postgres_certificate",
    },
    # The migrations read the registry of providers (0037, 0038), which refuses a key file that is missing.
    "migrate": {"database_url_owner", "provider_keys", "postgres_certificate"},
    "admin": {"database_url_api", "provider_keys", "postgres_certificate"},
    "default-models": {"provider_keys"},
    # The backup (`make backup`) reads the database as its owner and encrypts to the backup recipient, a public key;
    # the restore (`make restore`) writes the database as the superuser and is handed the private key on its input.
    # Neither is given the wiki's own secrets: a backup holds no key of the wiki's.
    "backup": {"backup_recipient", "database_url_owner", "postgres_certificate"},
    "restore": {"database_url_superuser", "postgres_certificate"},
}

# The database's certificate, which every service that connects to the database trusts and no other, and its private
# key, which the database alone is given (ADR-0029). What such a service is told: TLS, the certificate checked
# against this file and the name asked for; the wiki's own connections and PostgreSQL's commands both read it.
DATABASE_CERTIFICATE = "postgres_certificate"
DATABASE_KEY = "postgres_key"
DATABASE = "postgres"
TOLD_TO_VERIFY_THE_DATABASE = {"PGSSLMODE": "verify-full", "PGSSLROOTCERT": f"/run/secrets/{DATABASE_CERTIFICATE}"}
# Where the database is given the file that says who may connect to it.
ACCESS_FILE = "/etc/postgresql/pg_hba.conf"
# The setting by which an installation says it is the demonstration: mail may go in the clear to its mail catcher,
# and to no other server (course_work/services/mail_settings.py).
MAIL_CATCHER_SETTING = "WIKI_MAIL_CATCHER"

# The public key backups are encrypted to (`make backup`).
BACKUP_RECIPIENT = "backup_recipient"

# The services that encrypt and decrypt with the data keys (ADR-0026); the commands run in the API's container
# (`exec api`) have them too. No other service is given them.
GIVEN_THE_DATA_KEYS = {"api", "worker"}

# The addresses of the account that owns the tables and of the database's superuser (docs/adr/0021).
OWNERS_AND_SUPERUSERS = {"database_url_owner", "database_url_superuser"}

# The default limits of the long-running services: memory, processors. Each is changed in the environment file by
# <SERVICE>_MEMORY, <SERVICE>_CPUS and <SERVICE>_PIDS, the service's name in capitals.
MB = 1024 * 1024
GB = 1024 * MB
DEFAULT_LIMITS: dict[str, tuple[int, float]] = {
    "proxy": (256 * MB, 0.5),
    "web": (512 * MB, 1),
    "api": (2 * GB, 2),
    "worker": (4 * GB, 2),
    "postgres": (2 * GB, 2),
    "ollama": (12 * GB, 8),
    "reranking": (4 * GB, 2),
    "checking": (2 * GB, 2),
    MALWARE_SCANNER: (3 * GB, 2),
    FETCHES_THE_SIGNATURES: (2 * GB, 1),
}

# What the local model runtime is told where it alone has the GPU, as measured on a GPU of 8 GB: with these the
# answering model, at the context the wiki asks for, runs wholly on the GPU, and the embedding model stays loaded
# beside it.
RUNTIME_SETTINGS_FOR_A_GPU_OF_8_GB = {
    "OLLAMA_FLASH_ATTENTION": "1",
    "OLLAMA_KV_CACHE_TYPE": "q8_0",
    "OLLAMA_NUM_PARALLEL": "1",
    "OLLAMA_MAX_LOADED_MODELS": "2",
    "LLAMA_ARG_FIT_TARGET": "0",
    "OLLAMA_KEEP_ALIVE": "-1",
}


def _compose_is_missing() -> str | None:
    """Why the configuration cannot be rendered here, or None when it can."""
    if shutil.which("docker") is None:
        return "the Docker command is not installed"
    if subprocess.run(["docker", "compose", "version"], capture_output=True).returncode != 0:
        return "the Docker command has no Compose"
    return None


_missing = _compose_is_missing()
pytestmark = pytest.mark.skipif(_missing is not None, reason=f"The rendered configuration needs Docker Compose: {_missing}")


# The folder every project is rendered in, removed when the tests end.
_PROJECT_FOLDER = tempfile.TemporaryDirectory(prefix="wiki-deployment-")


@functools.cache
def _rendered(files: tuple[str, ...], settings: tuple[tuple[str, str], ...]) -> dict:
    # Only the settings given here decide: neither the tests' own variables nor the developer's reach the rendering.
    environment = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith("WIKI_") and not name.endswith(("_MEMORY", "_CPUS", "_PIDS", "_SUBNET"))
    }
    # Nor does the production.env of the developer's checkout, which the containers of the Python image are given
    # whole: the project's folder is an empty one and the settings are its production.env, as in an installation.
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


def render(*files: str, settings: dict[str, str] | None = None) -> dict:
    """What Docker Compose resolves from the files, with the settings as the installation's environment file."""
    return _rendered(files, tuple(sorted((settings or {}).items())))


@pytest.fixture(params=sorted(PROJECTS))
def project(request) -> str:
    return request.param


@pytest.fixture
def services(project: str) -> dict[str, dict]:
    return render(*PROJECTS[project])["services"]


def long_running(services: dict[str, dict]) -> dict[str, dict]:
    """The services the project starts and keeps; the others are run once by a command and removed."""
    return {
        name: service
        for name, service in services.items()
        if not service.get("profiles") and name != PUTS_THE_TLS_FRONT
    }


def secrets_of(service: dict) -> set[str]:
    return {secret["source"] for secret in service.get("secrets", [])}


# Every GPU of the machine, as Docker Compose resolves what an overlay keeps for a service: `count: all` reads -1.
EVERY_GPU = [{"driver": "nvidia", "count": -1, "capabilities": ["gpu"]}]


def given_the_gpu(services: dict[str, dict]) -> dict[str, list[dict]]:
    """The services a device of the machine is kept for, each with what is kept for it, whole."""
    kept = {
        name: service.get("deploy", {}).get("resources", {}).get("reservations", {}).get("devices", [])
        for name, service in services.items()
    }
    return {name: devices for name, devices in kept.items() if devices}


def test_the_published_ports_are_exactly_those_named_for_the_project(project: str, services: dict[str, dict]) -> None:
    published = {
        name: {(port.get("host_ip", ""), str(port["published"])) for port in service["ports"]}
        for name, service in services.items()
        if service.get("ports")
    }

    assert published == PUBLISHED[project]


def test_the_internal_network_has_no_way_out_and_holds_every_long_running_service(project: str) -> None:
    configuration = render(*PROJECTS[project])

    assert configuration["networks"]["internal"].get("internal") is True
    for name, service in long_running(configuration["services"]).items():
        assert ("internal" in service.get("networks", {})) == (name != FETCHES_THE_SIGNATURES), name


def test_only_the_services_named_for_the_project_are_on_a_network_with_a_way_out(project: str) -> None:
    configuration = render(*PROJECTS[project])
    with_a_way_out = {name for name, network in configuration["networks"].items() if not network.get("internal")}

    on_one = {
        name
        for name, service in configuration["services"].items()
        # A network mode other than "none" shares another's network or the machine's.
        if with_a_way_out & set(service.get("networks", {})) or service.get("network_mode", "none") != "none"
    }

    fetchers = {FETCHES_THE_MODELS, FETCHES_THE_TEI_MODELS, FETCHES_THE_SIGNATURES}
    assert on_one <= WITH_A_WAY_OUT | ALSO_WITH_A_WAY_OUT.get(project, set()) | fetchers | {LOG_SHIPPER}
    assert on_one >= {"proxy", "api", "worker"}


def test_the_models_are_fetched_by_a_container_run_once_and_the_runtime_that_stays_has_no_way_out(
    project: str,
) -> None:
    configuration = render(*PROJECTS[project])
    services = configuration["services"]
    fetching, runtime = services[FETCHES_THE_MODELS], services["ollama"]

    # Not long-running: started by its command only, never restarted, and nothing waits for it.
    assert FETCHES_THE_MODELS not in long_running(services)
    assert fetching.get("restart", "no") == "no"
    assert not any(FETCHES_THE_MODELS in service.get("depends_on", {}) for service in services.values())
    # It writes into the volume the runtime reads, and is alone on its network, which has a way out.
    assert {volume["source"] for volume in fetching["volumes"]} == {
        volume["source"] for volume in runtime["volumes"] if volume["source"] != PUTS_THE_TLS_FRONT
    }
    (network,) = fetching["networks"]
    assert not configuration["networks"][network].get("internal")
    on_it = {name for name, service in services.items() if network in service.get("networks", {})}
    assert on_it == {FETCHES_THE_MODELS, FETCHES_THE_TEI_MODELS}
    assert set(runtime["networks"]) == {"internal"}
    assert "network_mode" not in runtime
    # The container that names the models to fetch is on no network at all.
    assert services["default-models"].get("network_mode") == "none"
    assert not services["default-models"].get("networks")
    # It is asked for the defaults of this project's runtime only: another provider's are not fetched into it.
    assert services["default-models"]["command"][-2:] == ["--local-runtime", "https://ollama"]


def test_the_reranking_and_checking_models_run_as_two_services_on_the_internal_network_only_from_fetched_models(
    project: str,
) -> None:
    configuration = render(*PROJECTS[project])
    services = configuration["services"]
    fetching = services[FETCHES_THE_TEI_MODELS]

    # Each a long-running TEI service of 1.10 or later, alone with its model, with no way out and fetching nothing.
    for name in TEI_SERVICES:
        service = services[name]
        assert name in long_running(services), name
        assert re.search(r"text-embeddings-inference:\w+-1\.(1\d|[2-9]\d)", service["image"]), name
        assert set(service["networks"]) == {"internal"}, name
        assert "network_mode" not in service, name
        assert not service.get("ports"), name
        assert service["environment"]["HF_HUB_OFFLINE"] == "1", name
        # It serves its model from the volume the fetching container writes, in the folder that container fetches it to.
        (volume,) = [volume for volume in service["volumes"] if volume["source"] != PUTS_THE_TLS_FRONT]
        assert volume["read_only"] is True, name
        assert {volume["source"]} == {v["source"] for v in fetching["volumes"]}, name
        model_folder = service["command"][service["command"].index("--model-id") + 1]
        assert model_folder.removeprefix(volume["target"] + "/") in fetching["command"], name
    # Fetched once by a container run once, never restarted, which nothing waits for.
    assert FETCHES_THE_TEI_MODELS not in long_running(services)
    assert fetching.get("restart", "no") == "no"
    assert not any(FETCHES_THE_TEI_MODELS in service.get("depends_on", {}) for service in services.values())
    assert services["reranking"]["command"] != services["checking"]["command"]


def test_the_malware_scanner_is_on_the_internal_network_only_and_is_handed_nothing_of_the_wikis(project: str) -> None:
    configuration = render(*PROJECTS[project])
    services = configuration["services"]
    scanner = services[MALWARE_SCANNER]

    # Long-running, with no way out and no published port: a file sent to it leaves the installation by no road.
    assert MALWARE_SCANNER in long_running(services)
    assert set(scanner["networks"]) == {"internal"}
    assert "network_mode" not in scanner
    assert not scanner.get("ports")
    # It is sent bytes over its stream protocol: it mounts neither the attachment files nor a secret, and writes
    # nowhere but temporary space in memory.
    assert not secrets_of(scanner)
    assert [(volume["type"], volume["target"], volume.get("read_only")) for volume in scanner["volumes"]] == [
        ("bind", "/etc/clamav/clamd.conf", True),
        ("volume", "/var/lib/clamav", True),
    ]
    assert scanner["read_only"] is True and scanner["tmpfs"] == ["/tmp"]
    # The image is named by its version and by its digest.
    assert re.fullmatch(r"clamav/clamav:\d+\.\d+\.\d+_base@sha256:[0-9a-f]{64}", scanner["image"])
    # The API and the worker are told its address by the project itself, in production and in every overlay.
    for name in ("api", "worker"):
        assert services[name]["environment"]["WIKI_MALWARE_SCANNER"] == f"{MALWARE_SCANNER}:3310", name
        assert services[name]["environment"]["WIKI_ENVIRONMENT"] == "production", name


def test_the_signatures_are_fetched_by_a_container_alone_on_a_network_of_its_own_and_read_by_the_scanner(
    project: str,
) -> None:
    configuration = render(*PROJECTS[project])
    services = configuration["services"]
    scanner, fetching = services[MALWARE_SCANNER], services[FETCHES_THE_SIGNATURES]

    # The scanner's own image, kept running: signatures that are not current tell no malware of today.
    assert FETCHES_THE_SIGNATURES in long_running(services)
    assert fetching["image"] == scanner["image"]
    assert fetching["entrypoint"][0] == "freshclam"
    # Alone on its network, which has a way out; so no container of the wiki reaches it, and it reaches none.
    (network,) = fetching["networks"]
    assert not configuration["networks"][network].get("internal")
    assert {name for name, service in services.items() if network in service.get("networks", {})} == {
        FETCHES_THE_SIGNATURES
    }
    assert not fetching.get("ports") and not secrets_of(fetching)
    # It writes the volume the scanner reads, and mounts nothing else of the installation's.
    written = [volume for volume in fetching["volumes"] if volume["type"] == "volume"]
    assert [(volume["source"], volume["target"], bool(volume.get("read_only"))) for volume in written] == [
        ("clamav-signatures", "/var/lib/clamav", False)
    ]
    assert {volume["source"] for volume in scanner["volumes"] if volume["type"] == "volume"} == {"clamav-signatures"}
    assert not any(
        "clamav-signatures" in {volume.get("source") for volume in service.get("volumes") or []}
        for name, service in services.items()
        if name not in (MALWARE_SCANNER, FETCHES_THE_SIGNATURES)
    )


def test_the_environment_file_cannot_take_the_malware_scanner_away_from_the_api_and_the_worker() -> None:
    settings = {"WIKI_MALWARE_SCANNER": "", "WIKI_ENVIRONMENT": "development"}

    services = render(PRODUCTION, settings=settings)["services"]

    for name in ("api", "worker"):
        environment = services[name]["environment"]
        assert (environment["WIKI_ENVIRONMENT"], environment["WIKI_MALWARE_SCANNER"]) == ("production", "clamav:3310")


def _megabytes(setting: str, file: str) -> int:
    """A size of the scanner's settings file, in MB."""
    (value,) = re.findall(rf"^{setting} (\d+)M$", (ROOT / "clamav" / file).read_text(encoding="utf-8"), re.MULTILINE)
    return int(value)


def test_the_scanner_takes_the_largest_attachment_the_wiki_can_be_set_to_and_reports_what_passes_its_limits() -> None:
    from course_work.services.attachments import LARGEST_MB_AT_MOST, LARGEST_UNPACKED_MB_AT_MOST

    settings = (ROOT / "clamav" / "clamd.conf").read_text(encoding="utf-8").splitlines()

    # A stream of the largest attachment a system administrator can allow is taken and scanned whole, and what it
    # unpacks to up to the largest unpacked attachment one can allow.
    assert _megabytes("StreamMaxLength", "clamd.conf") >= LARGEST_MB_AT_MOST
    assert _megabytes("MaxFileSize", "clamd.conf") >= LARGEST_MB_AT_MOST
    assert _megabytes("MaxScanSize", "clamd.conf") >= LARGEST_UNPACKED_MB_AT_MOST
    # Without this the scanner calls clean whatever passes a limit of its own.
    assert "AlertExceedsMax yes" in settings
    # The port the wiki asks it on, and the signatures where the volume is.
    assert "TCPSocket 3310" in settings
    assert "DatabaseDirectory /var/lib/clamav" in settings
    assert "DatabaseDirectory /var/lib/clamav" in (ROOT / "clamav" / "freshclam.conf").read_text(encoding="utf-8")


def test_the_api_takes_the_address_a_request_came_from_only_from_the_reverse_proxy(project: str) -> None:
    configuration = render(*PROJECTS[project])
    services = configuration["services"]
    api = services["api"]

    # The API believes the forwarded address of a request that comes from one network, which has no way out and holds
    # the reverse proxy and the API alone: no other container can pass a made-up address for a client's.
    network = configuration["networks"][BETWEEN_THE_PROXY_AND_THE_API]
    assert network.get("internal") is True
    assert [pool["subnet"] for pool in network["ipam"]["config"]] == [api["environment"]["FORWARDED_ALLOW_IPS"]]
    on_it = {name for name, service in services.items() if BETWEEN_THE_PROXY_AND_THE_API in service.get("networks", {})}
    assert on_it == {"proxy", "api"}
    # The reverse proxy reaches the API by a name the API has on that network only, so from its address there.
    (name,) = api["networks"][BETWEEN_THE_PROXY_AND_THE_API]["aliases"]
    for other, joined in api["networks"].items():
        assert other == BETWEEN_THE_PROXY_AND_THE_API or name not in ((joined or {}).get("aliases") or []), other
    assert name not in services
    assert f"reverse_proxy https://{name}:8000" in (ROOT / "Caddyfile").read_text(encoding="utf-8")


def test_the_network_between_the_reverse_proxy_and_the_api_is_changed_by_a_setting_of_the_environment_file() -> None:
    configuration = render(PRODUCTION, settings={"PROXY_SUBNET": "10.99.0.0/29"})

    assert configuration["networks"][BETWEEN_THE_PROXY_AND_THE_API]["ipam"]["config"] == [{"subnet": "10.99.0.0/29"}]
    assert configuration["services"]["api"]["environment"]["FORWARDED_ALLOW_IPS"] == "10.99.0.0/29"


def test_every_service_has_limits_of_memory_processor_and_processes(services: dict[str, dict]) -> None:
    for name, service in services.items():
        assert int(service.get("mem_limit", 0)) > 0, name
        assert float(service.get("cpus", 0)) > 0, name
        assert int(service.get("pids_limit", 0)) > 0, name


def test_the_default_limits_are_those_of_the_specification() -> None:
    services = render(PRODUCTION)["services"]

    limits = {name: (int(service["mem_limit"]), float(service["cpus"])) for name, service in long_running(services).items()}

    assert limits == DEFAULT_LIMITS


def test_each_limit_is_changed_by_a_setting_of_the_environment_file() -> None:
    names = sorted(long_running(render(PRODUCTION)["services"]))
    settings: dict[str, str] = {}
    for number, name in enumerate(names):
        settings[f"{name.upper()}_MEMORY"] = f"{100 + number}m"
        settings[f"{name.upper()}_CPUS"] = str((number + 1) / 4)
        settings[f"{name.upper()}_PIDS"] = str(70 + number)

    services = render(PRODUCTION, settings=settings)["services"]

    for number, name in enumerate(names):
        assert int(services[name]["mem_limit"]) == (100 + number) * MB, name
        assert float(services[name]["cpus"]) == pytest.approx((number + 1) / 4), name
        assert int(services[name]["pids_limit"]) == 70 + number, name


def test_no_service_may_gain_privileges(services: dict[str, dict]) -> None:
    for name, service in services.items():
        assert "no-new-privileges:true" in service.get("security_opt", []), name
        assert not service.get("privileged"), name


def test_the_wikis_own_containers_run_without_root_read_only_and_without_capabilities(
    services: dict[str, dict],
) -> None:
    own = {name: service for name, service in services.items() if name not in THIRD_PARTY}

    assert {"api", "worker", "web"} <= set(own)
    for name, service in own.items():
        user = str(service.get("user", "")).split(":")[0]
        assert (user in ("0", "root")) == (name in OWN_AS_ROOT), name
        assert user != "", name
        assert service.get("read_only") is True, name
        assert service.get("cap_drop") == ["ALL"], name
        assert not service.get("cap_add"), name


def secrets_in_the_environment(services: dict[str, dict]) -> set[str]:
    """Every "service: variable" whose value is a secret or a database address with a password."""
    # A whole word of the name: WIKI_AI_CHUNK_TOKENIZER and WIKI_USER_DAILY_TOKENS are ordinary settings.
    secret_name = re.compile(r"(?:^|_)(?:SECRET|PASSWORD|KEYS?|TOKEN|DATABASE_URL)(?:_|$)")
    address_with_a_password = re.compile(r"://[^/@\s]*:[^/@\s]+@")

    found = set()
    for name, service in services.items():
        for variable, value in (service.get("environment") or {}).items():
            value = value or ""
            # A setting named as a secret names the file its secret is read from, and nothing else.
            names_its_file = variable.endswith("_FILE") and value.startswith("/run/secrets/")
            if address_with_a_password.search(value) or (secret_name.search(variable) and value and not names_its_file):
                found.add(f"{name}: {variable}")
    return found


def test_no_environment_holds_a_secret_or_a_database_address_with_a_password(services: dict[str, dict]) -> None:
    assert secrets_in_the_environment(services) == set()


def test_a_secret_put_into_the_environment_file_is_found_and_an_ordinary_setting_is_not() -> None:
    ordinary = {"WIKI_AI_CHUNK_TOKENIZER": "some/tokenizer", "WIKI_USER_DAILY_TOKENS": "1000", "WIKI_SMTP_HOST": "mail"}
    secret = {
        "WIKI_SMTP_PASSWORD": "a password",
        "WIKI_DATA_KEYS": "1 a key",
        "WIKI_OWNER_DATABASE_URL": "postgresql://postgres/wiki",
        "WIKI_MAIL_FROM": "postgresql://wiki_owner:a-password@postgres/wiki",
    }

    services = render(PRODUCTION, settings=ordinary | secret)["services"]

    # The containers of the Python image are given the environment file whole.
    assert services["api"]["environment"]["WIKI_AI_CHUNK_TOKENIZER"] == "some/tokenizer"
    assert {found.split(": ")[1] for found in secrets_in_the_environment(services)} == set(secret)


def test_each_service_is_given_exactly_its_secrets(services: dict[str, dict]) -> None:
    given = {name: secrets_of(service) for name, service in services.items() if secrets_of(service)}

    assert given == {name: secrets for name, secrets in SECRETS.items() if name in services}


def test_the_data_keys_go_to_the_api_and_the_worker_alone_by_their_file(services: dict[str, dict]) -> None:
    given = {name for name, service in services.items() if "data_keys" in secrets_of(service)}
    named = {
        name
        for name, service in services.items()
        if (service.get("environment") or {}).get("WIKI_DATA_KEYS_FILE") == "/run/secrets/data_keys"
    }

    assert given == named == GIVEN_THE_DATA_KEYS


def test_the_wikis_old_secret_is_gone(project: str) -> None:
    configuration = json.dumps(render(*PROJECTS[project]))

    assert "wiki_secret" not in configuration
    assert "JWT" not in configuration.upper()


def test_the_worker_only_reads_attachments(services: dict[str, dict]) -> None:
    mounts = [volume for volume in services["worker"]["volumes"] if volume["source"] == "attachments"]

    assert len(mounts) == 1
    assert mounts[0].get("read_only") is True
    # The API, which stores them, is the one that writes.
    assert any(
        volume["source"] == "attachments" and not volume.get("read_only") for volume in services["api"]["volumes"]
    )


def test_only_the_services_that_handle_attachment_files_mount_them(services: dict[str, dict]) -> None:
    mounting = {
        name
        for name, service in services.items()
        if any(volume.get("source") == "attachments" for volume in service.get("volumes") or [])
    }

    # The files are encrypted (ADR-0026): the API and the worker read them with the data keys; the backup and the
    # restore carry them as they are. The command that creates the first system administrator stores none.
    assert mounting == {"api", "worker", "backup", "restore"}


def test_the_backup_recipient_goes_only_to_the_backup_command(services: dict[str, dict]) -> None:
    given = {name for name, service in services.items() if BACKUP_RECIPIENT in secrets_of(service)}

    assert given == {"backup"}
    assert "backup" not in long_running(services)


def test_the_backup_reads_attachments_only_on_the_internal_network(services: dict[str, dict]) -> None:
    backup = services["backup"]

    assert [(volume["source"], volume.get("read_only")) for volume in backup["volumes"]] == [("attachments", True)]
    assert set(backup["networks"]) == {"internal"}
    assert "network_mode" not in backup


def test_the_restore_writes_attachments_on_the_internal_network_and_is_run_once(services: dict[str, dict]) -> None:
    restore = services["restore"]

    assert [(volume["source"], bool(volume.get("read_only"))) for volume in restore["volumes"]] == [
        ("attachments", False)
    ]
    assert set(restore["networks"]) == {"internal"}
    assert "restore" not in long_running(services)


def test_no_long_running_service_holds_the_owners_or_the_superusers_address(services: dict[str, dict]) -> None:
    for name, service in long_running(services).items():
        assert not secrets_of(service) & OWNERS_AND_SUPERUSERS, name
        for variable in service.get("environment") or {}:
            assert "OWNER" not in variable and "SUPERUSER" not in variable, f"{name}: {variable}"


def connects_to_the_database(service: dict) -> bool:
    """Whether the service is given the address of a database account."""
    return any(secret.startswith("database_url_") for secret in secrets_of(service))


def test_every_service_that_connects_to_the_database_is_told_to_verify_it_over_tls(services: dict[str, dict]) -> None:
    connecting = {name for name, service in services.items() if connects_to_the_database(service)}

    assert {"api", "worker", "accounts", "migrate", "admin", "backup", "restore"} <= connecting
    for name, service in services.items():
        environment = service.get("environment") or {}
        told = {variable: value for variable, value in environment.items() if variable.startswith("PGSSL")}
        trusts = DATABASE_CERTIFICATE in secrets_of(service)
        if name in connecting:
            assert (told, trusts) == (TOLD_TO_VERIFY_THE_DATABASE, True), name
        elif name != DATABASE:
            assert (told, trusts) == ({}, False), name
        # Nothing of the environment file or of the service turns the checking off for one account.
        assert not [variable for variable in environment if variable.startswith("PG") and variable not in told], name


def test_the_databases_private_key_goes_to_the_database_alone(services: dict[str, dict]) -> None:
    assert {name for name, service in services.items() if DATABASE_KEY in secrets_of(service)} == {DATABASE}


def test_the_database_is_started_with_tls_and_takes_no_connection_without_it(services: dict[str, dict]) -> None:
    database = services[DATABASE]
    settings = [setting for flag, setting in zip(database["command"], database["command"][1:]) if flag == "-c"]

    # On the command, so that it holds whatever the data volume's own configuration says.
    assert database["command"][0] == "postgres"
    assert "ssl=on" in settings
    assert f"ssl_cert_file=/run/secrets/{DATABASE_CERTIFICATE}" in settings
    assert f"hba_file={ACCESS_FILE}" in settings
    assert "ssl_min_protocol_version=TLSv1.3" in settings
    [access_file] = [volume for volume in database["volumes"] if volume["target"] == ACCESS_FILE]
    assert (access_file["type"], access_file.get("read_only")) == ("bind", True)
    assert Path(access_file["source"]).name == "pg_hba.conf"
    # The key is copied for the database's own user into memory, never onto the data volume; then the image's own
    # start-up is run with the command.
    [key_file] = [setting.split("=", 1)[1] for setting in settings if setting.startswith("ssl_key_file=")]
    assert str(Path(key_file).parent) in database["tmpfs"]
    assert f"/run/secrets/{DATABASE_KEY} {key_file}" in database["entrypoint"][-2]
    assert 'exec docker-entrypoint.sh "$@"' in database["entrypoint"][-2].replace("$$", "$")


def test_the_access_file_admits_the_network_only_over_tls_by_password() -> None:
    lines = [
        line.split()
        for line in (ROOT / "pg_hba.conf").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    over_the_network = [line for line in lines if line[0] != "local"]

    # `host` would match a connection with or without TLS: every line names which, and without it the answer is no.
    assert {line[0] for line in over_the_network} == {"hostssl", "hostnossl"}
    for kind, database, user, address, method in over_the_network:
        assert method == ("scram-sha-256" if kind == "hostssl" else "reject"), (kind, method)
    assert ["hostnossl", "all", "all", "all", "reject"] in over_the_network


needs_make = pytest.mark.skipif(shutil.which("make") is None, reason="The Makefile's commands need make")
needs_openssl = pytest.mark.skipif(shutil.which("openssl") is None, reason="The database's certificate needs openssl")


def make_in(folder: Path, *arguments: str) -> subprocess.CompletedProcess:
    """`make` run for an installation whose secrets and environment file are in `folder`. For commands that ask
    nothing of Docker."""
    environment = {name: value for name, value in os.environ.items() if name not in ("GPU", "MAKEFLAGS")}
    return subprocess.run(
        ["make", *arguments, f"SECRETS={folder / 'secrets'}", f"ENV_FILE={folder / 'production.env'}"],
        cwd=ROOT, env=environment, capture_output=True, text=True, encoding="utf-8",
    )  # fmt: skip


@needs_make
@needs_openssl
def test_make_secrets_writes_the_databases_certificate_for_the_name_in_every_address_and_keeps_one_that_exists(
    tmp_path: Path,
) -> None:
    secrets = tmp_path / "secrets"

    written = make_in(tmp_path, "secrets")

    assert written.returncode == 0, written.stderr
    certificate, key = secrets / DATABASE_CERTIFICATE, secrets / DATABASE_KEY
    # The name every connection checks is the one each address asks for.
    hosts = {
        re.fullmatch(r"postgresql://[^@]+@([^:/]+):\d+/\w+", (secrets / name).read_text(encoding="utf-8").strip())[1]
        for name in ("database_url_superuser", "database_url_owner", "database_url_api", "database_url_worker",
                     "database_url_expirer")
    }  # fmt: skip
    assert hosts == {DATABASE}
    shown = x509.load_pem_x509_certificate(certificate.read_bytes())
    names = shown.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert names.get_values_for_type(x509.DNSName) == [DATABASE]
    # Its own authority, so the clients that trust this one file trust the database and nothing else.
    shown.verify_directly_issued_by(shown)
    assert shown.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    private = serialization.load_pem_private_key(key.read_bytes(), password=None)
    assert private.public_key().public_numbers() == shown.public_key().public_numbers()
    assert shown.not_valid_after_utc - datetime.now(UTC) > timedelta(days=9 * 365)
    # No address turns the checking off or names another way: TLS is told to each container, not in an address.
    assert "ssl" not in "".join((secrets / f"database_url_{a}").read_text(encoding="utf-8") for a in ("api", "owner"))
    before = certificate.read_bytes(), key.read_bytes()

    again = make_in(tmp_path, "secrets")

    assert again.returncode == 0, again.stderr
    assert f"kept     {certificate}" in again.stdout and f"kept     {key}" in again.stdout
    assert (certificate.read_bytes(), key.read_bytes()) == before
    assert make_in(tmp_path, "database-certificate").returncode == 0
    assert (certificate.read_bytes(), key.read_bytes()) == before


@needs_make
@needs_openssl
def test_an_installation_from_before_the_certificate_is_told_what_to_run_and_an_upgrade_writes_it_alone(
    tmp_path: Path,
) -> None:
    secrets = tmp_path / "secrets"
    assert make_in(tmp_path, "secrets").returncode == 0
    (secrets / DATABASE_CERTIFICATE).unlink()
    (secrets / DATABASE_KEY).unlink()
    others = {file.name: file.read_bytes() for file in secrets.iterdir() if file.is_file()}

    refused = make_in(tmp_path, "files")

    assert refused.returncode != 0
    assert f"The secret file {secrets / DATABASE_CERTIFICATE} is missing. Run: make secrets" in refused.stderr

    # What `make upgrade` runs before it looks for the files and asks Docker for anything.
    upgrade = what_make_would_run("upgrade").stdout.splitlines()
    assert upgrade[0].startswith("sh database-certificate.sh ")
    assert make_in(tmp_path, "database-certificate").returncode == 0

    assert {DATABASE_CERTIFICATE, DATABASE_KEY} <= {file.name for file in secrets.iterdir()}
    assert {name: (secrets / name).read_bytes() for name in others} == others
    # Half a pair is of no use, and is not written over.
    (secrets / DATABASE_KEY).unlink()
    half = make_in(tmp_path, "database-certificate")
    assert half.returncode != 0 and "Delete it, then: make secrets" in half.stderr


def test_the_project_is_not_the_development_project(project: str) -> None:
    production = render(*PROJECTS[project])
    development = render(DEVELOPMENT)

    assert production["name"] != development["name"]
    volumes = {volume["name"] for volume in production["volumes"].values()}
    assert not volumes & {volume["name"] for volume in development.get("volumes", {}).values()}


def test_the_demonstration_is_the_production_project_with_a_mail_catcher() -> None:
    production = render(PRODUCTION)
    demonstration = render(PRODUCTION, DEMONSTRATION)

    assert demonstration["name"] == production["name"]
    assert demonstration["volumes"] == production["volumes"]
    assert demonstration["secrets"] == production["secrets"]
    assert set(demonstration["services"]) - set(production["services"]) == {"mailpit"}
    # Where the wiki sends mail is set on its Mail page, so no service of production differs, but that the API is
    # told it is the demonstration: only so may it send in the clear, and only to the mail catcher.
    api = demonstration["services"]["api"]
    of_production = production["services"]["api"]["environment"]
    assert api["environment"] == of_production | {MAIL_CATCHER_SETTING: "true"}
    as_in_production = demonstration["services"] | {"api": api | {"environment": of_production}}
    assert {name: as_in_production[name] for name in production["services"]} == production["services"]
    assert "internal" in demonstration["services"]["mailpit"]["networks"]


def test_only_a_project_with_the_mail_catcher_says_it_is_the_demonstration_and_only_to_the_api(project: str) -> None:
    services = render(*PROJECTS[project])["services"]
    told = {name for name, service in services.items() if MAIL_CATCHER_SETTING in (service.get("environment") or {})}

    assert told == ({"api"} if "mailpit" in services else set())


def test_the_mail_catcher_has_the_limits_of_the_specification() -> None:
    mail_catcher = render(PRODUCTION, DEMONSTRATION)["services"]["mailpit"]

    assert (int(mail_catcher["mem_limit"]), float(mail_catcher["cpus"])) == (128 * MB, 0.25)
    assert int(mail_catcher["pids_limit"]) > 0


SETTINGS_FOR_TESTS = {
    "WIKI_TEST_DATAMARKING_OFF",
    "WIKI_TEST_CONTENT_SCAN_OFF",
    "WIKI_TEST_WITHOUT_HUB_FILTER",
    "WIKI_TEST_MEANING_ONLY",
}


def test_the_test_build_is_the_demonstration_whose_api_and_worker_are_the_test_image_given_the_settings() -> None:
    demonstration = render(PRODUCTION, DEMONSTRATION)
    test_build = render(PRODUCTION, DEMONSTRATION, TEST_BUILD)

    # The overlay's own anchors ("x-...") are shown in the rendering beside the project.
    assert {key: value for key, value in test_build.items() if key != "services" and not key.startswith("x-")} == {
        key: value for key, value in demonstration.items() if key != "services" and not key.startswith("x-")
    }
    differing = {
        name for name, service in demonstration["services"].items() if test_build["services"][name] != service
    }
    assert differing == {"api", "worker"}
    for name in differing:
        shown, was = test_build["services"][name], demonstration["services"][name]
        assert (shown["image"], shown["build"]["target"]) == ("wiki-backend-test", "test-build")
        unchanged = {"environment", "image", "build"}
        assert {k: v for k, v in shown.items() if k not in unchanged} == {k: v for k, v in was.items() if k not in unchanged}
        added = {k: v for k, v in shown["environment"].items() if k not in was["environment"]}
        assert added == dict.fromkeys(SETTINGS_FOR_TESTS, "false")
        assert {k: v for k, v in shown["environment"].items() if k in was["environment"]} == was["environment"]


def test_the_test_build_takes_a_setting_for_tests_from_the_command() -> None:
    environment = {**os.environ, "WIKI_TEST_MEANING_ONLY": "true"}
    command = ["docker", "compose", "--project-directory", _PROJECT_FOLDER.name]
    for file in (PRODUCTION, DEMONSTRATION, TEST_BUILD):
        command += ["-f", str(ROOT / file)]
    result = subprocess.run(
        [*command, "config", "--format", "json"], cwd=ROOT, env=environment, capture_output=True, text=True, encoding="utf-8"
    )
    assert result.returncode == 0, result.stderr

    for name in ("api", "worker"):
        assert json.loads(result.stdout)["services"][name]["environment"]["WIKI_TEST_MEANING_ONLY"] == "true"


def test_no_project_without_the_test_build_sets_a_setting_for_tests_or_builds_the_test_image() -> None:
    for files in (PROJECTS["production"], PROJECTS["demonstration"]):
        for service in render(*files)["services"].values():
            assert not SETTINGS_FOR_TESTS & set(service.get("environment") or {})
            assert (service.get("build") or {}).get("target") in (None, "installed")


def test_only_the_test_stage_writes_the_marker_and_an_image_built_without_a_stage_named_is_without_it() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    stages = re.split(r"^FROM ", dockerfile, flags=re.M)[1:]

    [writing] = [stage for stage in stages if "TEST_BUILD" in stage]
    assert writing.splitlines()[0].endswith("AS test-build")
    assert "test-build" not in stages[-1].splitlines()[0]
    assert "course_work/TEST_BUILD" in (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()


# ---------- the log destination ----------


def test_the_log_shipper_is_started_only_where_a_log_destination_is_named_and_is_alone_on_its_way_out(
    project: str,
) -> None:
    configuration = render(*PROJECTS[project])
    services = configuration["services"]
    shipper = services[LOG_SHIPPER]

    # Not started with the wiki unless its profile is asked for, which `make` does where a destination is named.
    assert shipper["profiles"] == ["logs"]
    assert shipper["restart"] == "unless-stopped"
    assert not any(LOG_SHIPPER in service.get("depends_on", {}) for service in services.values())
    # A fixed version of Fluent Bit.
    assert re.fullmatch(r"fluent/fluent-bit:\d+\.\d+\.\d+", shipper["image"])
    # Its network has a way out and holds it alone: it reaches the destination and no container of the wiki.
    (network,) = shipper["networks"]
    assert not configuration["networks"][network].get("internal")
    assert {name for name, service in services.items() if network in service.get("networks", {})} == {LOG_SHIPPER}
    assert "network_mode" not in shipper
    assert not shipper.get("ports")


def test_the_log_shipper_reads_dockers_log_files_as_root_without_capabilities_and_writes_only_its_own_volume(
    services: dict[str, dict],
) -> None:
    shipper = services[LOG_SHIPPER]

    # Docker's log files are root's. Root here holds no capability, on a read-only file system.
    assert shipper["user"] == "0:0"
    assert shipper["read_only"] is True
    assert shipper["cap_drop"] == ["ALL"]
    assert not shipper.get("cap_add")
    assert "no-new-privileges:true" in shipper["security_opt"]
    assert (int(shipper["mem_limit"]), float(shipper["cpus"])) == (128 * MB, 0.25)
    assert int(shipper["pids_limit"]) == 64
    mounts = {volume["target"]: volume for volume in shipper["volumes"]}
    assert set(mounts) == {"/fluent-bit/etc/log-shipper.yaml", "/var/lib/docker/containers", "/state"}
    assert mounts["/fluent-bit/etc/log-shipper.yaml"]["read_only"] is True
    assert mounts["/var/lib/docker/containers"]["source"] == "/var/lib/docker/containers"
    assert mounts["/var/lib/docker/containers"]["read_only"] is True
    # What waits to be sent outlives the container.
    assert (mounts["/state"]["type"], mounts["/state"]["source"]) == ("volume", "log-shipper-state")
    assert shipper["command"] == ["-c", "/fluent-bit/etc/log-shipper.yaml"]


def test_no_service_is_given_dockers_socket(services: dict[str, dict]) -> None:
    for name, service in services.items():
        for volume in service.get("volumes") or []:
            assert "docker.sock" not in str(volume.get("source", "")), name


def test_the_log_destination_named_in_the_environment_file_reaches_the_log_shipper_and_the_worker() -> None:
    unset = render(PRODUCTION)["services"]
    named = render(
        PRODUCTION,
        settings={
            "WIKI_DOMAIN": "wiki.example.org",
            "WIKI_LOG_DESTINATION_HOST": "logs.example.org",
            "WIKI_LOG_DESTINATION_PORT": "1514",
            "DOCKER_CONTAINERS": "/srv/docker/containers",
        },
    )["services"]

    assert unset[LOG_SHIPPER]["environment"] == {
        "WIKI_PROJECT": "wiki",
        "WIKI_DOMAIN": "localhost",
        "WIKI_LOG_DESTINATION_HOST": "",
        "WIKI_LOG_DESTINATION_PORT": "6514",
    }
    assert named[LOG_SHIPPER]["environment"] == {
        "WIKI_PROJECT": "wiki",
        "WIKI_DOMAIN": "wiki.example.org",
        "WIKI_LOG_DESTINATION_HOST": "logs.example.org",
        "WIKI_LOG_DESTINATION_PORT": "1514",
    }
    assert "/srv/docker/containers" in {volume["source"] for volume in named[LOG_SHIPPER]["volumes"]}
    # The worker is given the environment file whole, and told where the destination's files are.
    assert "WIKI_LOG_DESTINATION_HOST" not in unset["worker"]["environment"]
    assert named["worker"]["environment"]["WIKI_LOG_DESTINATION_HOST"] == "logs.example.org"
    assert named["worker"]["environment"]["WIKI_LOG_DESTINATION_PORT"] == "1514"
    for services in (unset, named):
        assert services["worker"]["environment"]["WIKI_LOG_DESTINATION_FOLDER"] == "/run/secrets/log_destination"
        assert "WIKI_LOG_DESTINATION_FOLDER" not in services["api"]["environment"]


def test_the_log_shipper_sends_over_tls_checking_the_destination_and_proving_itself_and_keeps_what_waits() -> None:
    configuration = yaml.safe_load((ROOT / "log-shipper.yaml").read_text(encoding="utf-8"))
    [reading] = configuration["pipeline"]["inputs"]
    [sending] = configuration["pipeline"]["outputs"]

    # The files of Docker's json-file driver, from their start; how far each was read and what waits are on the volume.
    assert reading["name"] == "tail"
    assert reading["path"] == "/var/lib/docker/containers/*/*-json.log"
    assert reading["read_from_head"] is True
    assert reading["db"].startswith("/state/")
    assert reading["storage.type"] == "filesystem"
    assert configuration["service"]["storage.path"].startswith("/state/")
    # Syslog over TLS with octet counting (RFC 5425) to the destination named, and to nowhere else.
    assert sending["name"] == "syslog"
    assert (sending["host"], sending["port"]) == ("${WIKI_LOG_DESTINATION_HOST}", "${WIKI_LOG_DESTINATION_PORT}")
    assert (sending["mode"], sending["syslog_format"]) == ("tls", "rfc5424")
    assert sending["syslog_framing"] == "octet_counting"
    # The destination's certificate and name are checked against the authority, and the wiki shows its own.
    assert sending["tls.verify"] is True
    assert sending["tls.verify_hostname"] is True
    assert sending["tls.vhost"] == "${WIKI_LOG_DESTINATION_HOST}"
    assert sending["tls.min_version"] == "TLSv1.2"
    assert sending["tls.ca_file"] == "/run/secrets/log_destination/ca.crt"
    assert sending["tls.crt_file"] == "/run/secrets/log_destination/client.crt"
    assert sending["tls.key_file"] == "/run/secrets/log_destination/client.key"
    # A destination out of reach is tried again without end.
    assert sending["retry_limit"] == "no_limits"


def make_with_an_environment_file(tmp_path: Path, *arguments: str, settings: str = "") -> subprocess.CompletedProcess:
    """`make` run with an environment file and a folder of secrets of the test's own."""
    environment_file = tmp_path / "production.env"
    # The registry of providers is not what is asked here.
    environment_file.write_text(f"WIKI_PROVIDERS_FILE=./providers.example.toml\n{settings}", encoding="utf-8")
    environment = {name: value for name, value in os.environ.items() if name not in ("GPU", "MAKEFLAGS")}
    return subprocess.run(
        ["make", *arguments, f"ENV_FILE={environment_file}", f"SECRETS={tmp_path / 'secrets'}"],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


needs_make_too = pytest.mark.skipif(shutil.which("make") is None, reason="The Makefile's commands need make")


@needs_make_too
def test_make_starts_the_log_shipper_with_the_wiki_only_where_the_environment_file_names_a_log_destination(
    tmp_path: Path,
) -> None:
    def starting(settings: str) -> str:
        result = make_with_an_environment_file(tmp_path, "--dry-run", "up", settings=settings)
        assert result.returncode == 0, result.stderr
        [line] = [line for line in result.stdout.splitlines() if line.startswith("docker compose") and " up " in line]
        return line

    assert "--profile" not in starting("")
    assert "--profile" not in starting("# WIKI_LOG_DESTINATION_HOST=logs.example.org\n")
    assert "--profile" not in starting("WIKI_LOG_DESTINATION_HOST=\n")
    assert "--profile logs up" in starting("WIKI_LOG_DESTINATION_HOST=logs.example.org\n")


@needs_make_too
def test_make_refuses_a_log_destination_without_its_files_naming_the_one_that_is_missing(tmp_path: Path) -> None:
    named = "WIKI_LOG_DESTINATION_HOST=logs.example.org\n"
    written = make_with_an_environment_file(tmp_path, "secrets")
    assert written.returncode == 0, written.stderr
    folder = tmp_path / "secrets" / "log_destination"

    # `make secrets` makes the folder, empty: with no destination named nothing more is asked.
    assert list(folder.iterdir()) == []
    assert make_with_an_environment_file(tmp_path, "files").returncode == 0
    for present, missing in (((), "ca.crt"), (("ca.crt",), "client.crt"), (("ca.crt", "client.crt"), "client.key")):
        for name in present:
            (folder / name).write_text("-----BEGIN", encoding="utf-8")
        refused = make_with_an_environment_file(tmp_path, "files", settings=named)
        assert refused.returncode != 0
        assert f"{folder / missing} is missing or empty" in refused.stderr
        assert "logs.example.org" in refused.stderr
    (folder / "client.key").write_text("-----BEGIN", encoding="utf-8")
    assert make_with_an_environment_file(tmp_path, "files", settings=named).returncode == 0


# ---------- the GPU ----------


def test_the_gpu_can_be_given_to_the_runtime_alone_with_its_settings_for_a_gpu_of_8_gb() -> None:
    production = render(PRODUCTION)["services"]

    services = render(PRODUCTION, GPU_TO_THE_RUNTIME)["services"]

    assert given_the_gpu(services) == {"ollama": EVERY_GPU}
    assert services["ollama"]["environment"] == production["ollama"]["environment"] | RUNTIME_SETTINGS_FOR_A_GPU_OF_8_GB
    # Nothing else differs from production: the reranking and checking services stay on the processor, in TEI's image
    # for it.
    runtime = {key: value for key, value in services["ollama"].items() if key not in ("deploy", "environment")}
    assert runtime == {key: value for key, value in production["ollama"].items() if key != "environment"}
    assert {name: service for name, service in services.items() if name != "ollama"} == {
        name: service for name, service in production.items() if name != "ollama"
    }


def test_the_gpu_given_to_all_three_reaches_the_runtime_and_the_reranking_and_checking_services_as_before() -> None:
    services = render(PRODUCTION, GPU_TO_ALL_THREE)["services"]

    assert given_the_gpu(services) == dict.fromkeys(("ollama", *TEI_SERVICES), EVERY_GPU)
    # The two TEI services in TEI's image for a GPU; the runtime as it ships, with none of the settings for 8 GB.
    for name in TEI_SERVICES:
        assert ":cuda-" in services[name]["image"], name
    assert services["ollama"]["environment"] == render(PRODUCTION)["services"]["ollama"]["environment"]


@pytest.mark.parametrize(
    ("overlay", "given"), [(GPU_TO_THE_RUNTIME, {"ollama"}), (GPU_TO_ALL_THREE, {"ollama", *TEI_SERVICES})]
)
def test_either_way_of_giving_the_gpu_is_put_on_the_development_project_too(overlay: str, given: set[str]) -> None:
    services = render(DEVELOPMENT, overlay)["services"]

    assert given_the_gpu(services) == dict.fromkeys(given, EVERY_GPU)


# ---------- the Makefile ----------



def what_make_would_run(*arguments: str) -> subprocess.CompletedProcess:
    """`make` asked what it would run for the command. Nothing is run."""
    environment = {name: value for name, value in os.environ.items() if name not in ("GPU", "MAKEFLAGS")}
    return subprocess.run(
        ["make", "--dry-run", *arguments], cwd=ROOT, env=environment, capture_output=True, text=True, encoding="utf-8"
    )


def files_make_names(*arguments: str) -> list[str]:
    """The Compose files `make` would start the wiki from, in order."""
    result = what_make_would_run(*arguments)
    assert result.returncode == 0, result.stderr
    [starting] = [line for line in result.stdout.splitlines() if line.startswith("docker compose") and " up " in line]
    return re.findall(r"-f (\S+)", starting)


# Every command of the Makefile that starts the wiki, as the operator gives it, with the files it adds of its own.
STARTS_THE_WIKI: list[tuple[tuple[str, ...], list[str]]] = [
    (("up",), []),
    (("demo",), [DEMONSTRATION]),
    (("upgrade",), []),
    (("test-build",), [DEMONSTRATION, TEST_BUILD]),
    (("restore", "BACKUP=backups/wiki.age", "KEY=key.txt"), []),
]


@needs_make
@pytest.mark.parametrize(("command", "its_own"), STARTS_THE_WIKI, ids=[command[0] for command, _ in STARTS_THE_WIKI])
def test_make_gives_the_gpu_to_all_three_to_the_runtime_alone_or_to_none_as_the_operator_says(
    command: tuple[str, ...], its_own: list[str]
) -> None:
    named = {gpu: files_make_names(*command, *gpu) for gpu in [(), ("GPU=1",), ("GPU=runtime",)]}

    assert named == {
        (): [PRODUCTION, *its_own],
        ("GPU=1",): [PRODUCTION, GPU_TO_ALL_THREE, *its_own],
        ("GPU=runtime",): [PRODUCTION, GPU_TO_THE_RUNTIME, *its_own],
    }


@needs_make
@pytest.mark.parametrize("mistyped", ["Runtime", "0", "all"])
def test_make_refuses_a_way_of_giving_the_gpu_it_does_not_know_and_starts_nothing(mistyped: str) -> None:
    result = what_make_would_run("up", f"GPU={mistyped}")

    assert result.returncode != 0
    # It says what it was given and the two ways there are.
    for said in (f"GPU={mistyped}", "GPU=1", "GPU=runtime"):
        assert said in result.stderr
    assert "docker compose" not in result.stdout


# Stands in for Docker: keeps what it was asked, then runs here what it was to run in the runtime's container.
DOCKER_STAND_IN = """#!/bin/sh
printf '%s\\n' "$*" >> "$ASKED/docker"
while [ "$#" -gt 0 ] && [ "$1" != ollama ]; do shift; done
shift
exec "$@"
"""
# Stands in for the runtime's command in its container: keeps the model it was to create and what it was to create
# it from, and fails, as the runtime does for a model it has not, where the test left the file `fails`.
RUNTIME_STAND_IN = """#!/bin/sh
[ "$1" = create ] && [ "$3" = -f ] || exit 2
printf '%s' "$2" > "$ASKED/created"
cat "$4" > "$ASKED/created-from"
[ ! -e "$ASKED/fails" ]
"""
# Where the stand-ins' commands are looked for after the stand-ins themselves: the system's folders only, so that
# neither Docker nor a runtime installed elsewhere on this machine can be met.
SYSTEM_FOLDERS = "/usr/bin:/bin"
# What is run there beside the stand-ins: make, and what its commands and the stand-ins call.
_not_in_the_system_folders = [
    command for command in ("make", "cp", "mktemp", "cat", "rm") if shutil.which(command, path=SYSTEM_FOLDERS) is None
]
needs_the_commands_beside_the_stand_ins = pytest.mark.skipif(
    bool(_not_in_the_system_folders),
    reason=f"With the stand-ins only {SYSTEM_FOLDERS} is searched, which lacks {', '.join(_not_in_the_system_folders)}",
)


def with_stand_ins(
    folder: Path, command: list[str], environment: dict[str, str] | None = None
) -> subprocess.CompletedProcess:
    """`command` run where Docker and the runtime's command are stand-ins, which keep in `folder` what they were asked.

    `environment` is what the operator's shell holds beside. Temporary files are made in `folder`/temporary.
    """
    commands, temporary = folder / "commands", folder / "temporary"
    commands.mkdir()
    temporary.mkdir()
    for name, script in (("docker", DOCKER_STAND_IN), ("ollama", RUNTIME_STAND_IN)):
        (commands / name).write_text(script, encoding="utf-8")
        (commands / name).chmod(0o755)
    path = f"{commands}:{SYSTEM_FOLDERS}"
    # Neither Docker nor a runtime of this machine is ever asked.
    assert shutil.which("docker", path=path) == str(commands / "docker")
    assert shutil.which("ollama", path=path) == str(commands / "ollama")
    return subprocess.run(
        command,
        cwd=ROOT,
        env={**(environment or {}), "PATH": path, "ASKED": str(folder), "TMPDIR": str(temporary)},
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def make_with_stand_ins(
    folder: Path, *arguments: str, environment: dict[str, str] | None = None
) -> subprocess.CompletedProcess:
    """`make` run with the stand-ins. The installation's environment file is one in `folder`: none is made in the
    checkout."""
    return with_stand_ins(folder, ["make", *arguments, f"ENV_FILE={folder / 'production.env'}"], environment)


@needs_the_commands_beside_the_stand_ins
def test_the_embedding_model_the_operator_names_is_kept_on_the_processor_in_the_runtimes_container(
    tmp_path: Path,
) -> None:
    result = make_with_stand_ins(tmp_path, "embedding-on-processor", "MODEL=bge-m3")

    assert result.returncode == 0, result.stderr
    [asked] = (tmp_path / "docker").read_text(encoding="utf-8").splitlines()
    assert re.match(rf"compose .*-f {re.escape(PRODUCTION)} exec (-T )?ollama ", asked)
    # The model is made anew under its own name from itself, with the runtime's parameter that keeps it off the GPU.
    assert (tmp_path / "created").read_text(encoding="utf-8") == "bge-m3"
    assert (tmp_path / "created-from").read_text(encoding="utf-8") == "FROM bge-m3\nPARAMETER num_gpu 0\n"
    assert list((tmp_path / "temporary").iterdir()) == []


@needs_the_commands_beside_the_stand_ins
def test_keeping_the_embedding_model_on_the_processor_leaves_no_file_in_the_container_when_the_runtime_refuses(
    tmp_path: Path,
) -> None:
    (tmp_path / "fails").touch()

    result = make_with_stand_ins(tmp_path, "embedding-on-processor", "MODEL=not-fetched")

    assert result.returncode != 0
    assert (tmp_path / "created").read_text(encoding="utf-8") == "not-fetched"
    assert list((tmp_path / "temporary").iterdir()) == []


@needs_the_commands_beside_the_stand_ins
@pytest.mark.parametrize("in_the_shell", [{}, {"MODEL": "qwen3:8b"}], ids=["no model anywhere", "a MODEL of the shell"])
def test_keeping_the_embedding_model_on_the_processor_is_refused_before_docker_is_asked_when_no_model_is_named(
    tmp_path: Path, in_the_shell: dict[str, str]
) -> None:
    result = make_with_stand_ins(tmp_path, "embedding-on-processor", environment=in_the_shell)

    assert result.returncode != 0
    assert "make embedding-on-processor MODEL=" in result.stderr
    assert not (tmp_path / "docker").exists()


@needs_the_commands_beside_the_stand_ins
def test_the_readmes_line_for_the_development_project_keeps_the_embedding_model_on_the_processor_as_make_does(
    tmp_path: Path,
) -> None:
    # The Makefile's commands are the production project's; the development project has the README's line instead.
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    [line] = [
        line
        for line in readme.splitlines()
        if line.startswith(f"docker compose -f {DEVELOPMENT} exec") and "ollama create" in line
    ]

    result = with_stand_ins(tmp_path, ["/bin/sh", "-c", line])

    assert result.returncode == 0, result.stderr
    [asked] = (tmp_path / "docker").read_text(encoding="utf-8").splitlines()
    assert re.match(rf"compose -f {re.escape(DEVELOPMENT)} exec (-T )?ollama ", asked)
    assert (tmp_path / "created").read_text(encoding="utf-8") == "bge-m3"
    assert (tmp_path / "created-from").read_text(encoding="utf-8") == "FROM bge-m3\nPARAMETER num_gpu 0\n"
    assert list((tmp_path / "temporary").iterdir()) == []


# Where the certificate of the wiki's address comes from, read from what the reverse proxy makes of its Caddyfile
# (ASVS 5.0.0 V12.2.2). The production file hands the installation's WIKI_CERTIFICATE to the reverse proxy; the
# Caddyfile is then adapted by the reverse proxy's own image, in a container without a network that is removed when it
# ends: nothing listens and no authority is asked. Without the Docker daemon or the image these are skipped, with that
# reason; the image is not fetched.
PUBLIC_NAME = "wiki.example.org"


def the_proxy(settings: dict[str, str] | None = None) -> dict:
    return render(PRODUCTION, settings=settings)["services"]["proxy"]


@functools.cache
def _adapted(settings: tuple[tuple[str, str], ...]) -> subprocess.CompletedProcess:
    proxy = the_proxy(dict(settings))
    image = proxy["image"]
    if subprocess.run(["docker", "image", "inspect", image], capture_output=True).returncode != 0:
        pytest.skip(f"Adapting the Caddyfile needs the Docker daemon and the image {image}, which is not fetched here")
    command = ["docker", "run", "--rm", "--network", "none"]
    command += ["--volume", f"{ROOT / 'Caddyfile'}:/etc/caddy/Caddyfile:ro"]
    # The reverse proxy's environment exactly as the production file gives it.
    for name, value in proxy["environment"].items():
        command += ["--env", f"{name}={value}"]
    command += [image, "caddy", "adapt", "--config", "/etc/caddy/Caddyfile"]
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8")


def adapted(**settings: str) -> dict:
    """The TLS part of the configuration the reverse proxy would run with these settings of production.env."""
    result = _adapted(tuple(sorted(settings.items())))
    assert result.returncode == 0, result.stderr
    configuration = json.loads(result.stdout)["apps"]
    routes = configuration["http"]["servers"]["srv0"]["routes"]
    served = [host for route in routes for match in route["match"] for host in match["host"]]
    assert served == [settings.get("WIKI_DOMAIN", "localhost")]
    return configuration.get("tls", {})


def test_the_production_file_asks_for_a_publicly_trusted_certificate_unless_the_installation_says_otherwise() -> None:
    assert the_proxy()["environment"]["WIKI_CERTIFICATE"] == "public"
    assert the_proxy({"WIKI_CERTIFICATE": "internal"})["environment"]["WIKI_CERTIFICATE"] == "internal"
    # A public authority is reached from the network with a way out, and checks the domain on both published ports.
    assert "outside" in the_proxy()["networks"]
    assert {port["published"] for port in the_proxy()["ports"]} == {"80", "443"}


def test_a_public_name_is_given_a_publicly_trusted_certificate_with_nothing_more_set() -> None:
    # Nothing names an issuer or a certificate, so the reverse proxy asks its default public authorities (ACME) and
    # its own authority issues nothing for the name.
    assert adapted(WIKI_DOMAIN=PUBLIC_NAME) == {}
    assert adapted(WIKI_DOMAIN=PUBLIC_NAME, WIKI_CERTIFICATE="public") == {}


def test_the_internal_authority_issues_only_where_the_installation_chooses_it() -> None:
    tls = adapted(WIKI_DOMAIN="wiki.corp.lan", WIKI_CERTIFICATE="internal")

    assert tls == {"automation": {"policies": [{"subjects": ["wiki.corp.lan"], "issuers": [{"module": "internal"}]}]}}


def test_a_certificate_supplied_as_files_is_the_one_served() -> None:
    tls = adapted(WIKI_DOMAIN=PUBLIC_NAME, WIKI_CERTIFICATE="files")

    (loaded,) = tls["certificates"]["load_files"]
    assert (loaded["certificate"], loaded["key"]) == ("/certificates/wiki.crt", "/certificates/wiki.key")
    assert "automation" not in tls
    assert any(volume["target"] == "/certificates" and volume.get("read_only") for volume in the_proxy()["volumes"])


def test_localhost_keeps_working_with_nothing_set() -> None:
    # No public authority issues for localhost; the reverse proxy itself falls back on its own authority for it.
    assert adapted() == {}


@pytest.mark.parametrize("mistyped", ["Public", "acme", "none", "off"])
def test_the_reverse_proxy_refuses_a_source_of_the_certificate_it_does_not_know(mistyped: str) -> None:
    result = _adapted((("WIKI_CERTIFICATE", mistyped), ("WIKI_DOMAIN", PUBLIC_NAME)))

    assert result.returncode != 0
    assert f"certificate-{mistyped}" in result.stderr
