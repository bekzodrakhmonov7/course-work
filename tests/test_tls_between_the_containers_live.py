"""A service behind its TLS front, asked from another container (ASVS 5.0.0 V12.3.3, docs/adr/0030).

A live check with throwaway containers on a network of their own with no way out, removed afterwards; no port is
published and no container of an installation is touched. The service is a plain HTTP server that listens on its
container's loopback address, started by the installation's own `tls-front/behind-tls.sh` behind the installation's own
front (`tls-front/Caddyfile`), with a certificate written by `internal-certificates.sh`. It is asked the way the
reverse proxy asks the API and the web client: by a reverse proxy that reaches it over TLS and believes one authority.

Skipped where Docker does not answer, where the reverse proxy's image is not on this machine (nothing is fetched
here), or without the openssl command.
"""

import re
import shutil
import subprocess
import time
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

# The image of the reverse proxy and of the front, as the production file names it.
IMAGE = re.search(r"^\s+image: (caddy:\S+)$", (ROOT / "compose.production.yaml").read_text(encoding="utf-8"), re.M)[1]


def docker(*arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *arguments], capture_output=True, text=True, encoding="utf-8")


def _cannot_run() -> str | None:
    if shutil.which("openssl") is None:
        return "the openssl command is not installed"
    if shutil.which("docker") is None or docker("info").returncode != 0:
        return "Docker does not answer"
    if docker("image", "inspect", IMAGE).returncode != 0:
        return f"the image {IMAGE} is not on this machine"
    return None


_reason = _cannot_run()
pytestmark = pytest.mark.skipif(_reason is not None, reason=f"The live check needs throwaway containers: {_reason}")

# What the service's container runs: the front put beside the script as the container `tls-front` of an installation
# puts it, then a plain HTTP server on the loopback address, port 8080, behind it.
SERVICE = """
mkdir /tls-front
cp /usr/bin/caddy /source/Caddyfile /source/behind-tls.sh /tls-front/
chmod 755 /tls-front/behind-tls.sh
exec /tls-front/behind-tls.sh 8080 caddy respond --listen 127.0.0.1:8080 --body "the service answered"
"""
# What asks it from the other container: a reverse proxy as the installation's. Asked at its own port 8081 it asks
# the service under the name the service's certificate was issued for, at 8082 under the service's other name.
ASKING = """
(over-internal-tls) {
	transport http {
		tls_trust_pool file /authority.crt
	}
}

:8081 {
	reverse_proxy https://web {
		import over-internal-tls
	}
}

:8082 {
	reverse_proxy https://another-name {
		import over-internal-tls
	}
}
"""
UNDER_ITS_NAME, UNDER_ANOTHER_NAME = "http://127.0.0.1:8081/", "http://127.0.0.1:8082/"


def certificates(folder: Path) -> Path:
    written = subprocess.run(
        ["sh", str(ROOT / "internal-certificates.sh"), str(folder)], capture_output=True, text=True
    )
    assert written.returncode == 0, written.stderr
    return folder


@pytest.fixture(scope="module")
def running(tmp_path_factory):
    """The service behind its front and two containers that ask it, one believing the authority that issued the
    service's certificate and one believing another: the names of the two."""
    folder = tmp_path_factory.mktemp("tls")
    ours, another = certificates(folder / "secrets"), certificates(folder / "another")
    (folder / "Caddyfile").write_text(ASKING, encoding="utf-8")
    mark = f"wiki-tls-check-{uuid.uuid4().hex[:8]}"
    network, service = f"{mark}-network", f"{mark}-service"
    believing, believing_another = f"{mark}-believing", f"{mark}-believing-another"
    try:
        assert docker("network", "create", "--internal", network).returncode == 0
        started = docker(
            # The web client's certificate stands in for the service's, so that is the service's name here.
            "run", "--detach", "--name", service, "--network", network, "--network-alias", "web",
            "--network-alias", "another-name",
            "--volume", f"{ROOT / 'tls-front'}:/source:ro",
            "--volume", f"{ours / 'internal_web.crt'}:/run/secrets/internal_certificate:ro",
            "--volume", f"{ours / 'internal_web.key'}:/run/secrets/internal_key:ro",
            "--entrypoint", "/bin/sh", IMAGE, "-euc", SERVICE,
        )  # fmt: skip
        assert started.returncode == 0, started.stderr
        for name, authority in ((believing, ours), (believing_another, another)):
            started = docker(
                "run", "--detach", "--name", name, "--network", network,
                "--volume", f"{folder / 'Caddyfile'}:/etc/caddy/Caddyfile:ro",
                "--volume", f"{authority / 'internal_ca.crt'}:/authority.crt:ro",
                IMAGE,
            )  # fmt: skip
            assert started.returncode == 0, started.stderr
        # Until the front and the two that ask have started.
        for _ in range(60):
            if asked(believing, UNDER_ITS_NAME).returncode == 0:
                break
            time.sleep(0.5)
        yield believing, believing_another
    finally:
        docker("rm", "--force", "--volumes", service, believing, believing_another)
        docker("network", "rm", network)


def asked(container: str, address: str) -> subprocess.CompletedProcess:
    """The address asked in plain HTTP from inside `container`."""
    return docker("exec", container, "wget", "-T", "5", "-qO-", address)


def test_the_service_answers_a_container_that_asks_over_tls_and_believes_its_authority(running) -> None:
    believing, _ = running

    answered = asked(believing, UNDER_ITS_NAME)

    assert answered.returncode == 0, answered.stderr
    assert answered.stdout == "the service answered"


def test_a_container_that_believes_another_authority_gets_no_answer_of_the_service(running) -> None:
    _, believing_another = running

    answered = asked(believing_another, UNDER_ITS_NAME)

    assert answered.returncode != 0
    assert "502" in answered.stderr and "the service answered" not in answered.stdout


def test_the_service_is_not_believed_under_a_name_its_certificate_does_not_hold(running) -> None:
    believing, _ = running

    # The same container under its other name on the network, which the certificate was not issued for.
    answered = asked(believing, UNDER_ANOTHER_NAME)

    assert answered.returncode != 0
    assert "502" in answered.stderr and "the service answered" not in answered.stdout


@pytest.mark.parametrize("port", ["8080", "80", "443"], ids=["the service's own port", "port 80", "the front's port"])
def test_a_plain_http_request_from_another_container_gets_no_answer_of_the_service(running, port: str) -> None:
    believing, _ = running

    answered = asked(believing, f"http://web:{port}/")

    assert answered.returncode != 0
    assert "the service answered" not in answered.stdout
    # On its own port and on 80 nothing listens for another container; the front's port speaks TLS only.
    assert ("400" if port == "443" else "refused") in answered.stderr
