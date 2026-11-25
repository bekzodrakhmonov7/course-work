"""The evaluation stack seen from Docker: a Compose project's containers and networks, and the captures of the
model-policy suite beside its containers. Run on the computer that runs the stack."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]
CAPTURE_IMAGE = "wiki-eval-tcpdump"


def _docker(*args: str, check: bool = True) -> str:
    done = subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", check=False)
    if check and done.returncode != 0:
        raise RuntimeError(f"docker {' '.join(args)} failed ({done.returncode}): {done.stderr.strip()}")
    return done.stdout


def container(project: str, service: str) -> str:
    """The name of the running container of `service` in the Compose project `project`."""
    names = _docker(
        "ps", "--filter", f"label=com.docker.compose.project={project}",
        "--filter", f"label=com.docker.compose.service={service}", "--format", "{{.Names}}",
    ).split()
    if len(names) != 1:
        raise RuntimeError(f"{project}: {len(names)} running containers of {service}")
    return names[0]


def subnets(project: str) -> list[str]:
    """The subnets of every network of the Compose project: inside them, a connection is not outbound."""
    ids = _docker("network", "ls", "-q", "--filter", f"label=com.docker.compose.project={project}").split()
    found = []
    for network in json.loads(_docker("network", "inspect", *ids)) if ids else []:
        found += [config["Subnet"] for config in (network.get("IPAM") or {}).get("Config") or [] if config.get("Subnet")]
    return found


def networks_of(name: str) -> dict:
    """The networks a container is attached to, with whether each is internal (no route out)."""
    attached = json.loads(_docker("inspect", name))[0]["NetworkSettings"]["Networks"]
    return {network: json.loads(_docker("network", "inspect", network))[0].get("Internal", False) for network in attached}


def build_capture_image() -> None:
    _docker("build", "-t", CAPTURE_IMAGE, str(REPOSITORY / "evaluation" / "harness" / "capture"))


def start_capture(name: str, folder: Path) -> str:
    """tcpdump in the network namespace of the container `name`, writing `folder/<name>.pcap`; the sidecar's name."""
    sidecar = f"{name}-capture"
    _docker("rm", "-f", sidecar, check=False)
    _docker(
        "run", "-d", "--name", sidecar, "--network", f"container:{name}", "--cap-add", "NET_RAW", "--cap-add",
        "NET_ADMIN", "-v", f"{Path(folder).resolve()}:/out", CAPTURE_IMAGE, "-i", "any", "-U", "-w", f"/out/{name}.pcap",
    )
    return sidecar


def stop_capture(sidecar: str) -> str:
    """Stops a capture (tcpdump writes what it holds as it ends) and returns its log."""
    _docker("stop", "-t", "10", sidecar)
    logs = subprocess.run(["docker", "logs", sidecar], capture_output=True, text=True, encoding="utf-8", check=False)
    log = logs.stdout + logs.stderr
    _docker("rm", sidecar, check=False)
    return log
