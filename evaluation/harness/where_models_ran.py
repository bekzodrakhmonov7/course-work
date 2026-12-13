"""Where each model of a run ran, on the GPU or on the processor (spec: complex questions, "The run's folder"): read
on this computer as soon as the run's questions are asked, while the models are still loaded, and kept in the run's
folder, so that its times can be read rightly.

No route of the wiki says where a model ran. Three commands do, each run from the repository's root and replaceable:

- the local model runtime's own list of the models it holds loaded (`ollama ps`), which names for each the share on
  the GPU and on the processor: the answering and the embedding model of an on-premises provider;
- the command line of every process that holds memory of the GPU, and the command line of every process of this
  computer: the reranking model and the checking model each run in a service of their own that is started with the
  model's name. A model named by a process that holds memory of the GPU ran on the GPU. One named only by another
  process of this computer ran on the processor. One no process is named with is "not known": its service runs on
  another computer, or under another name than the question records give the model.

What the commands printed is kept beside run.toml: ollama_ps.txt as it was; gpu_processes.txt with the whole command
line of a process named with a reranking or checking model of the run, and of any other process the program alone,
never its arguments, as the folder is kept in the repository; model_processes.txt with those of all the processes of
this computer that are named with such a model. A run gone on with adds what they print then after what they printed
before, and keeps where a model ran when it cannot be told anew. A command that fails, cannot be run or cannot be read
as a command does not fail the run: its models are written as "not known", with what the command said.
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
# them: a container's processes are among them. It fails where there is no such driver, and where the command line
# of a process it lists cannot be read.
DEFAULT_GPU_PROCESSES = (
    "sh -c 'pids=$(nvidia-smi --query-compute-apps=pid --format=csv,noheader) || exit 1; "
    'for pid in $pids; do tr "\\0" " " < /proc/$pid/cmdline || exit 1; echo; done\''
)
# The command line of every process of this computer, one a line: a container's processes are among them.
DEFAULT_PROCESSES = "ps -eo args"
GPU, PROCESSOR, BOTH, CLOUD, NOT_KNOWN = "GPU", "processor", "GPU and processor", "cloud provider", "not known"
NOT_LOADED = "the local model runtime did not list it as loaded when the run ended"
NO_PROCESS = "no process of this computer is started with its name"


class CommandFailed(RuntimeError):
    """A command that says where models ran ended with an error."""


def where_models_ran(
    folder: Path,
    answering_models: dict[str, dict],
    answers: list[dict],
    *,
    ollama_ps: str,
    gpu_processes: str,
    processes: str,
    earlier: list[dict] = (),
) -> list[dict]:
    """Where each model that worked for the run ran: the answering and embedding model of each hub asked
    (`answering_models`, as run.toml keeps them) and the reranking and checking models the question records of
    `answers` name. What the three commands printed is kept in `folder`. A model of which it cannot be told now is
    given as `earlier`, what a run gone on with read before, says of it."""
    loaded = _output(ollama_ps)
    on_gpu, on_this_computer = _output(gpu_processes), _output(processes)
    hubs = list(answering_models.values())
    ran = [_of_the_runtime("answering", model["name"], model.get("location"), loaded) for model in hubs]
    ran += [_of_the_runtime("embedding", model["embedding_model"]["name"], None, loaded) for model in hubs]
    services = {
        purpose: sorted({answer[f"{purpose}_model"] for answer in answers if answer.get(f"{purpose}_model")})
        for purpose in ("reranking", "checking")
    }
    for purpose, names in services.items():
        ran += [_of_a_service(purpose, name, on_gpu, on_this_computer) for name in names]
    named = [name for names in services.values() for name in names]
    _keep(folder / "ollama_ps.txt", loaded)
    _keep(folder / "gpu_processes.txt", on_gpu, lambda line: line if _names(line, named) else line.split()[0])
    _keep(folder / "model_processes.txt", on_this_computer, lambda line: line if _names(line, named) else None)
    known = {(model["purpose"], model["model"]): model for model in earlier if model["ran_on"] != NOT_KNOWN}
    ran = [
        known.get((model["purpose"], model["model"]), model) if model["ran_on"] == NOT_KNOWN else model for model in ran
    ]
    return [model for place, model in enumerate(ran) if model not in ran[:place]]


def loaded_models(listing: str) -> dict[str, str]:
    """What `ollama ps` lists under PROCESSOR for each model it names, e.g. "100% GPU" or "41%/59% CPU/GPU"."""
    rows = [re.split(r"\s{2,}", line.strip()) for line in listing.splitlines() if line.strip()]
    if not rows:
        return {}
    name, processor = rows[0].index("NAME"), rows[0].index("PROCESSOR")
    return {row[name]: row[processor] for row in rows[1:] if len(row) > max(name, processor)}


def _output(command: str) -> str | CommandFailed:
    """What `command` printed; its failure when it failed, could not be run or cannot be read as a command. Bytes that
    are no text, as a process's command line may hold, are replaced."""
    try:
        done = subprocess.run(
            shlex.split(command),
            cwd=REPOSITORY,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except (OSError, ValueError, IndexError) as not_run:
        return CommandFailed(f"`{command}` could not be run: {not_run}")
    if done.returncode != 0:
        return CommandFailed(f"`{command}` failed ({done.returncode}): {done.stderr.strip()[-500:]}")
    return done.stdout


def _keep(file: Path, printed: str | CommandFailed, kept=lambda line: line) -> None:
    """Adds to `file` what a command `printed`: each line that is not empty as `kept` gives it, none where it gives
    none; nothing of a command that failed."""
    if isinstance(printed, CommandFailed):
        return
    lines = [kept(line) for line in printed.splitlines() if line.strip()]
    with file.open("a", encoding="utf-8") as added:
        added.writelines(f"{line}\n" for line in lines if line is not None)


def _names(line: str, models: list[str]) -> bool:
    """Whether the command line of a process names one of `models`."""
    return any(model in line for model in models)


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


def _of_a_service(
    purpose: str, name: str, on_gpu: str | CommandFailed, on_this_computer: str | CommandFailed
) -> dict:
    """The reranking or checking model: on the GPU when a process holding memory of it is started with its name, on
    the processor when only another process of this computer is; not known when none is, or the processes could not
    be listed."""
    model = {"purpose": purpose, "model": name}
    if isinstance(on_gpu, CommandFailed):
        return {**model, "ran_on": NOT_KNOWN, "note": str(on_gpu)}
    if _names(on_gpu, [name]):
        return {**model, "ran_on": GPU}
    if isinstance(on_this_computer, CommandFailed):
        return {**model, "ran_on": NOT_KNOWN, "note": str(on_this_computer)}
    if _names(on_this_computer, [name]):
        return {**model, "ran_on": PROCESSOR}
    return {**model, "ran_on": NOT_KNOWN, "note": NO_PROCESS}
