"""A rebuild of the search index for a run (spec: complex questions, "The run as one command on Linux"): started as a
system administrator once the run's settings are in force, and waited for until its work is done in every hub, so
that every question of the run is answered from passages cut under the run's indexing settings.

    uv run python -m evaluation.harness rebuild-search-index --in-force in_force.json [--every 30]

`--in-force` is the file `settings --out` wrote. A rebuild is started only while the indexing settings in force are
those the file says the run was set to: the passages are cut by them. A start the wiki refuses by a limit (a rebuild
is started once in ten minutes from one network address) is waited out for as long as the wiki says and tried again,
however often. The wait reads the indexing overview every `--every` seconds and has no time limit of its own: the
work is done when the overview shows no hub with a rebuild left. Whenever what it shows changes, the command prints
how far the rebuild has come, with every cause of delay the overview names: a hub without its embedding model, the
causes of delayed versions, and a version delayed for longer than the wiki-wide setting. The file is then told of the
rebuild (`rebuild`: when it was started, for how many versions, when its work was done), and `ask --in-force` keeps
that in the run folder. A refusal ends the command with 1, so that the run asks nothing.

What the indexing overview does not say is whether the rebuild of a version failed: a hub's rebuild reads as done once
no version of it is left, and a version whose rebuild failed answers from its old passages. The check of the expected
quotes that a run makes after the rebuild reads the passages as they then are.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import httpx

from evaluation.harness import in_force
from evaluation.harness.api import Session
from evaluation.harness.cli import add_connection, wiki_of

START = "/admin/reindex"
OVERVIEW = "/admin/indexing"
# How many seconds pass between two readings of the indexing overview unless the run says.
EVERY = 30.0


class RebuildRefused(RuntimeError):
    """The rebuild of the search index cannot be started or waited for: nothing may be asked."""


def start(admin: Session, sleep: Callable[[float], None], say: Callable[[str], None]) -> dict:
    """Starts a rebuild of the search index as the system administrator `admin`: when it was started and for how many
    versions. A refusal by a limit is waited out by `sleep` for as long as the wiki says, said by `say`, and the start
    tried again; any other refusal is the run's."""
    while True:
        try:
            response = admin.raw("POST", START)
        except httpx.TransportError as unreached:
            raise RebuildRefused(f"{START}: the wiki could not be reached: {unreached!r}") from unreached
        if response.status_code == 202:
            return {"started_at": _now(), "versions": response.json()["versions"]}
        refusal = in_force.sentence(response.text)
        if response.status_code != 429:
            raise RebuildRefused(f"{START}: the wiki refused ({response.status_code}): {refusal}")
        seconds = float(response.headers.get("retry-after", "60"))
        say(
            f"{_clock()} The wiki refused to start a rebuild, which it starts once in ten minutes: {refusal} "
            f"Waiting {seconds:g} s, then the start is tried again."
        )
        sleep(seconds)


def wait(admin: Session, sleep: Callable[[float], None], say: Callable[[str], None], every: float = EVERY) -> str:
    """Waits until the indexing overview, read as `admin` every `every` seconds, shows no hub with a rebuild left:
    when that was. No time limit; `say` is given how far the rebuild has come whenever that changes."""
    said = None
    while True:
        overview = in_force.asked(admin.get, OVERVIEW)
        if (now := progress(overview)) != said:
            say(f"{_clock()} {now}")
            said = now
        if not _rebuilding(overview):
            return _now()
        sleep(every)


def progress(overview: dict) -> str:
    """How far a rebuild has come as the indexing `overview` shows it, in one line: the versions left, in all and in
    each hub that has any, and every cause of delay the overview names."""
    hubs = overview["hubs"]
    if rebuilding := {hub["name"]: hub["rebuild"] for hub in _rebuilding(overview)}:
        each = "; ".join(f"{name}: {of['done']} done, {of['left']} left" for name, of in rebuilding.items())
        line = f"Rebuild: {_versions(sum(of['left'] for of in rebuilding.values()))} left ({each})."
    else:
        line = "Rebuild: no version left in any hub."
    causes = [f"{hub['name']} is without its embedding model" for hub in hubs if hub["without_embedding_model"]]
    causes += [
        f"{hub['name']}: {_versions(cause['versions'])} delayed ({cause['reason']})"
        for hub in hubs
        for cause in hub["delay_reasons"]
    ]
    if overview["delayed_too_long"]:
        causes.append(f"a version has been delayed for longer than {overview['delay_notice_minutes']} minutes")
    return f"{line} Delay, as the indexing overview names it: {'; '.join(causes)}." if causes else line


def _rebuilding(overview: dict) -> list[dict]:
    """The hubs of the overview in which a rebuild still has a version left."""
    return [hub for hub in overview["hubs"] if hub["rebuild"] and hub["rebuild"]["left"]]


def _versions(count: int) -> str:
    return f"{count} version{'' if count == 1 else 's'}"


def _now() -> str:
    return f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}"


def _clock() -> str:
    return f"{datetime.now():%H:%M:%S}"


def add_command(commands, *, root: Path, evaluation: Path) -> None:
    """The `rebuild-search-index` command."""
    made = commands.add_parser(
        "rebuild-search-index", help="start a rebuild of the search index for a run and wait until its work is done"
    )
    made.add_argument(
        "--in-force",
        required=True,
        help="the file `settings --out` wrote: a rebuild is started only under the indexing settings it says, and it "
        "is told of the rebuild, for `ask --in-force`",
    )
    made.add_argument(
        "--every",
        type=float,
        default=EVERY,
        help="the seconds between two readings of the indexing overview while waiting (default %(default)s)",
    )
    add_connection(made, root)
    made.add_argument("--fixture", default=str(evaluation / "fixture" / "fixture.toml"))
    made.set_defaults(command_function=_command)


def _command(args) -> int:
    file, say = Path(args.in_force), partial(print, flush=True)
    try:
        try:
            set_for_the_run = in_force.kept(file)["wiki_wide_settings"]["indexing"]
        except (OSError, ValueError, KeyError, TypeError) as unread:
            raise RebuildRefused(f"--in-force {file} is not a file `settings --out` wrote: {unread!r}") from unread
        wiki = wiki_of(args)
        admin = in_force.administrator(wiki, Path(args.fixture))
        now = in_force.asked(admin.get, in_force.GROUPS["indexing"])
        if differences := in_force.differences(set_for_the_run, now):
            raise RebuildRefused(
                f"The indexing settings in force are not those the run was set to ({'; '.join(differences)}), so no "
                "rebuild was started. Set the run's settings again (`settings`)"
            )
        rebuild = start(admin, wiki.sleep, say)
        say(f"{_clock()} A rebuild of the search index was started for {_versions(rebuild['versions'])}.")
        rebuild["work_done_at"] = wait(admin, wiki.sleep, say, args.every)
    except (RebuildRefused, in_force.SettingsRefused) as refused:
        print(f"The run stopped: {refused}", file=sys.stderr)
        return 1
    in_force.told(file, rebuild=rebuild)
    say(f"The rebuild's work is done in every hub: {file}")
    return 0
