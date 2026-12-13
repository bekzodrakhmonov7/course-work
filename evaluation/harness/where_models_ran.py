"""Where each model of a run ran, on the GPU or on the processor (spec: complex questions, "The run's folder"): read
on this computer as soon as the run's questions are asked, while the models are still loaded, and kept in the run's
folder, so that its times can be read rightly.

No route of the wiki says where a model ran. Two commands do, each run from the repository's root and replaceable:

- the local model runtime's own list of the models it holds loaded (`ollama ps`), which names for each the share on
  the GPU and on the processor: the answering and the embedding model of an on-premises provider;
- the command line of every process that holds memory of the GPU: the reranking model and the checking model each
  run in a service of their own that is started with the model's name, so a model named there ran on the GPU, and
  one that is not ran on the processor.

What each command printed is kept beside run.toml as it was (ollama_ps.txt, gpu_processes.txt). A command that fails
does not fail the run: its models are written as "not known", with what the command said.
"""

from __future__ import annotations

import re
import shlex
import subprocess
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]
# The local model runtime's list of loaded models, asked in its container.
DEFAULT_OLLAMA_PS = "docker compose --env-file production.env -f compose.production.yaml exec -T ollama ollama ps"
# The command line of every process holding memory of the GPU, one a line, as this computer's NVIDIA driver lists
# them: a container's processes are among them. It fails where there is no such driver.
DEFAULT_GPU_PROCESSES = (
    "sh -c 'pids=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader) || exit 1; "
    'for pid in $pids; do tr "\\0" " " < /proc/$pid/cmdline; echo; done\''
)
GPU, PROCESSOR, BOTH, CLOUD, NOT_KNOWN = "GPU", "processor", "GPU and processor", "cloud provider", "not known"
NOT_LOADED = "the local model runtime did not list it as loaded when the run ended"


class CommandFailed(RuntimeError):
    """A command that says where models ran ended with an error."""


def where_models_ran(
    folder: Path, answering_models: dict[str, dict], answers: list[dict], *, ollama_ps: str, gpu_processes: str
) -> list[dict]:
    """Where each model that worked for the run ran: the answering and embedding model of each hub asked
    (`answering_models`, as run.toml keeps them) and the reranking and checking models the question records of
    `answers` name. The output of the two commands is kept in `folder`."""
    loaded = _kept(folder / "ollama_ps.txt", ollama_ps)
    on_gpu = _kept(folder / "gpu_processes.txt", gpu_processes)
    hubs = list(answering_models.values())
    ran = [_of_the_runtime("answering", model["name"], model.get("location"), loaded) for model in hubs]
    ran += [_of_the_runtime("embedding", model["embedding_model"]["name"], None, loaded) for model in hubs]
    for purpose in ("reranking", "checking"):
        named = sorted({answer[f"{purpose}_model"] for answer in answers if answer.get(f"{purpose}_model")})
        ran += [_of_a_service(purpose, name, on_gpu) for name in named]
    return [model for place, model in enumerate(ran) if model not in ran[:place]]


def loaded_models(listing: str) -> dict[str, str]:
    """What `ollama ps` lists under PROCESSOR for each model it names, e.g. "100% GPU" or "41%/59% CPU/GPU"."""
    rows = [re.split(r"\s{2,}", line.strip()) for line in listing.splitlines() if line.strip()]
    if not rows:
        return {}
    name, processor = rows[0].index("NAME"), rows[0].index("PROCESSOR")
    return {row[name]: row[processor] for row in rows[1:] if len(row) > max(name, processor)}


def _kept(file: Path, command: str) -> str | CommandFailed:
    """The output of `command`, written to `file` as it was; its failure when it failed."""
    try:
        done = subprocess.run(
            shlex.split(command), cwd=REPOSITORY, capture_output=True, text=True, encoding="utf-8", check=False
        )
    except OSError as missing:
        return CommandFailed(f"`{command}` could not be run: {missing}")
    if done.returncode != 0:
        return CommandFailed(f"`{command}` failed ({done.returncode}): {done.stderr.strip()[-500:]}")
    file.write_text(done.stdout, encoding="utf-8")
    return done.stdout


def _of_the_runtime(purpose: str, name: str, location: str | None, listing: str | CommandFailed) -> dict:
    """An answering or embedding model: as the local model runtime lists it; else at its cloud provider, or not
    known."""
    model = {"purpose": purpose, "model": name}
    try:
        loaded = {} if isinstance(listing, CommandFailed) else loaded_models(listing)
    except ValueError:
        listing = CommandFailed("the local model runtime's list of loaded models names no NAME or no PROCESSOR")
        loaded = {}
    # A name without a tag is the runtime's ":latest".
    listed = loaded.get(name) or loaded.get(f"{name}:latest")
    if listed:
        on_gpu, on_processor = "GPU" in listed, "CPU" in listed
        place = BOTH if on_gpu and on_processor else GPU if on_gpu else PROCESSOR if on_processor else NOT_KNOWN
        return {**model, "ran_on": place, "as_listed": listed}
    if location == "cloud":
        return {**model, "ran_on": CLOUD}
    return {**model, "ran_on": NOT_KNOWN, "note": str(listing) if isinstance(listing, CommandFailed) else NOT_LOADED}


def _of_a_service(purpose: str, name: str, on_gpu: str | CommandFailed) -> dict:
    """The reranking or checking model: on the GPU when a process holding memory of it is started with its name."""
    model = {"purpose": purpose, "model": name}
    if isinstance(on_gpu, CommandFailed):
        return {**model, "ran_on": NOT_KNOWN, "note": str(on_gpu)}
    return {**model, "ran_on": GPU if any(name in line for line in on_gpu.splitlines()) else PROCESSOR}
