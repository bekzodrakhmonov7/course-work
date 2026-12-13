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
from pathlib import Path

import pytest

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
# The network the reverse proxy reaches the API on.
BETWEEN_THE_PROXY_AND_THE_API = "proxy-api"

# Containers of images the wiki does not build run as their images ship them: of the container rules only the limits
# and "may not gain privileges" are asked of them. Every other service is the wiki's own.
THIRD_PARTY = {"proxy", "postgres", "ollama", "models", "mailpit", *TEI_SERVICES}
# The wiki's own containers that run as root: the fetching of the TEI models writes the volume TEI reads, which is
# root's. The other rules hold for it.
OWN_AS_ROOT = {FETCHES_THE_TEI_MODELS}

# Exactly the secrets each service is given; a service not named here is given none.
SECRETS: dict[str, set[str]] = {
    "api": {"data_keys", "database_url_api", "provider_keys"},
    "worker": {"data_keys", "database_url_worker", "database_url_expirer", "provider_keys"},
    "postgres": {"postgres_password"},
    "accounts": {
        "database_url_superuser",
        "database_url_owner",
        "database_url_api",
        "database_url_worker",
        "database_url_expirer",
    },
    # The migrations read the registry of providers (0037, 0038), which refuses a key file that is missing.
    "migrate": {"database_url_owner", "provider_keys"},
    "admin": {"database_url_api", "provider_keys"},
    "default-models": {"provider_keys"},
    # The backup (`make backup`) reads the database as its owner and encrypts to the backup recipient, a public key;
    # the restore (`make restore`) writes the database as the superuser and is handed the private key on its input.
    # Neither is given the wiki's own secrets: a backup holds no key of the wiki's.
    "backup": {"backup_recipient", "database_url_owner"},
    "restore": {"database_url_superuser"},
}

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
    return {name: service for name, service in services.items() if not service.get("profiles")}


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
        assert "internal" in service.get("networks", {}), name


def test_only_the_services_named_for_the_project_are_on_a_network_with_a_way_out(project: str) -> None:
    configuration = render(*PROJECTS[project])
    with_a_way_out = {name for name, network in configuration["networks"].items() if not network.get("internal")}

    on_one = {
        name
        for name, service in configuration["services"].items()
        # A network mode other than "none" shares another's network or the machine's.
        if with_a_way_out & set(service.get("networks", {})) or service.get("network_mode", "none") != "none"
    }

    fetchers = {FETCHES_THE_MODELS, FETCHES_THE_TEI_MODELS}
    assert on_one <= WITH_A_WAY_OUT | ALSO_WITH_A_WAY_OUT.get(project, set()) | fetchers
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
    assert {volume["source"] for volume in fetching["volumes"]} == {volume["source"] for volume in runtime["volumes"]}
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
    assert services["default-models"]["command"][-2:] == ["--local-runtime", "http://ollama:11434"]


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
        (volume,) = service["volumes"]
        assert volume["read_only"] is True, name
        assert {volume["source"]} == {v["source"] for v in fetching["volumes"]}, name
        model_folder = service["command"][service["command"].index("--model-id") + 1]
        assert model_folder.removeprefix(volume["target"] + "/") in fetching["command"], name
    # Fetched once by a container run once, never restarted, which nothing waits for.
    assert FETCHES_THE_TEI_MODELS not in long_running(services)
    assert fetching.get("restart", "no") == "no"
    assert not any(FETCHES_THE_TEI_MODELS in service.get("depends_on", {}) for service in services.values())
    assert services["reranking"]["command"] != services["checking"]["command"]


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
    assert f"reverse_proxy {name}:8000" in (ROOT / "Caddyfile").read_text(encoding="utf-8")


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
    # Where the wiki sends mail is set on its Mail page, so no service of production differs.
    assert {name: demonstration["services"][name] for name in production["services"]} == production["services"]
    assert "internal" in demonstration["services"]["mailpit"]["networks"]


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


# ---------- the GPU ----------


def test_the_gpu_can_be_given_to_the_runtime_alone_with_its_settings_for_a_gpu_of_8_gb() -> None:
    production = render(PRODUCTION)["services"]

    services = render(PRODUCTION, GPU_TO_THE_RUNTIME)["services"]

    assert given_the_gpu(services) == {"ollama": EVERY_GPU}
    assert services["ollama"]["environment"] == RUNTIME_SETTINGS_FOR_A_GPU_OF_8_GB
    # Nothing else differs from production: the reranking and checking services stay on the processor, in TEI's image
    # for it.
    runtime = {key: value for key, value in services["ollama"].items() if key not in ("deploy", "environment")}
    assert runtime == production["ollama"]
    assert {name: service for name, service in services.items() if name != "ollama"} == {
        name: service for name, service in production.items() if name != "ollama"
    }


def test_the_gpu_given_to_all_three_reaches_the_runtime_and_the_reranking_and_checking_services_as_before() -> None:
    services = render(PRODUCTION, GPU_TO_ALL_THREE)["services"]

    assert given_the_gpu(services) == dict.fromkeys(("ollama", *TEI_SERVICES), EVERY_GPU)
    # The two TEI services in TEI's image for a GPU; the runtime as it ships, with none of the settings for 8 GB.
    for name in TEI_SERVICES:
        assert ":cuda-" in services[name]["image"], name
    assert not services["ollama"].get("environment")


@pytest.mark.parametrize(
    ("overlay", "given"), [(GPU_TO_THE_RUNTIME, {"ollama"}), (GPU_TO_ALL_THREE, {"ollama", *TEI_SERVICES})]
)
def test_either_way_of_giving_the_gpu_is_put_on_the_development_project_too(overlay: str, given: set[str]) -> None:
    services = render(DEVELOPMENT, overlay)["services"]

    assert given_the_gpu(services) == dict.fromkeys(given, EVERY_GPU)


# ---------- the Makefile ----------

needs_make = pytest.mark.skipif(shutil.which("make") is None, reason="The Makefile's commands need make")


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
