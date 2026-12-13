"""A rebuild of the search index for a run (spec: complex questions, "The run as one command on Linux"): started as a
system administrator once the run's settings are in force, and waited for until its work is done in every hub, so
that every question of the run is answered from passages cut under the run's indexing settings.

    uv run python -m evaluation.harness rebuild-search-index --in-force in_force.json [--taken-from <kept file>]

`--in-force` is the file `settings --out` wrote. A rebuild is started only while the indexing settings in force are
those the file says the run was set to: the passages are cut by them. A start the wiki refuses by a limit (a rebuild
is started once in ten minutes from one network address) is waited out for as long as the wiki says and sent again,
as the harness's client does with every request. The wait reads the indexing overview every `EVERY` seconds and has
no time limit of its own: the work is done when the overview shows no hub with a rebuild left. Whenever what it shows
changes, the command prints how far the rebuild has come, with every cause of delay the overview names: a hub without
its embedding model, the causes of delayed versions, and a version delayed for longer than the wiki-wide setting. A
reading the wiki does not answer is made again, and a session that ended is signed in again: the rebuild goes on in
the wiki whatever becomes of the wait.

The file is told of the rebuild (`rebuild`) as soon as it is started (`commit`, `started_at`, `versions`), and again
once its work is done (`work_done_at`, `versions_not_rebuilt`, `versions_ended_unseen`); `ask --in-force` keeps that
in the run folder. A version whose rebuild failed answers from its old passages. The indexing overview shows it only
while its hub has a version left: such a version leaves those left without entering those done. The command counts
them (`versions_not_rebuilt`), and where there is one it ends with 1 once the work is done, as after any refusal, so
that the run asks nothing. A hub with no version left shows no rebuild at all, so how the versions ended that a hub
still had left when it was last read is not seen: `versions_ended_unseen` says how many they were, and the check of
the expected quotes that a run makes after the rebuild reads the passages as they then are.

With `--taken-from`, the file a run with a rebuild kept, no rebuild is started: the rebuild that run made is taken
over as this run's, with what that run changed for it (`taken_over_from`: its named settings and their values
before), for the run of a second question file or one repeated after its check of the expected quotes failed. It is
taken over only when its work was done and failed for no version the overview showed, it was made at this commit, and
the indexing settings then are those of this run. What was saved or indexed since is not known to the command.
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import httpx

from evaluation.harness import in_force
from evaluation.harness.api import ApiError, Session
from evaluation.harness.cli import add_connection, wiki_of

START = "/admin/reindex"
OVERVIEW = "/admin/indexing"
# How many seconds pass between two readings of the indexing overview.
EVERY = 30.0


class RebuildRefused(RuntimeError):
    """The rebuild of the search index cannot be started or waited for: nothing may be asked."""


def start(admin: Session, say: Callable[[str], None]) -> dict:
    """Starts a rebuild of the search index as the system administrator `admin`: when it was started and for how many
    versions. A refusal by a limit is waited out and the start sent again as the harness's client does with every
    request, and `say` is given why the run waits; any other refusal is the run's."""

    def refused_for_now(response: httpx.Response, seconds: float) -> None:
        say(
            f"{_clock()} The wiki refused to start a rebuild, which it starts once in ten minutes: "
            f"{in_force.sentence(response.text)} Waiting {seconds:g} s, then the start is tried again."
        )

    started = in_force.asked(admin.post, START, expect=(202,), waited_out=refused_for_now)
    return {"started_at": _now(), "versions": started["versions"]}


def wait(
    admin: Session,
    sign_in: Callable[[], Session],
    versions: int,
    sleep: Callable[[float], None],
    say: Callable[[str], None],
) -> dict[str, object]:
    """Waits until the indexing overview, read as `admin` every `EVERY` seconds, shows no hub with a rebuild left, of
    a rebuild started for `versions` versions: when that was (`work_done_at`), for how many versions the overview
    showed the rebuild to fail (`versions_not_rebuilt`, and `failed`: the same said by hub), and how many ended
    where it shows nothing (`versions_ended_unseen`). No time limit; `say` is given how far the rebuild has come
    whenever that changes. A reading the wiki does not answer is made again after the same wait, for as long as it
    takes: the rebuild goes on in the wiki all the while. A session that ended is signed in again by `sign_in`; any
    other refusal of a reading is the run's."""
    said, hubs, signed_in_again = None, {}, False
    while True:
        try:
            overview = admin.get(OVERVIEW)
        except (httpx.TransportError, ApiError) as unread:
            status = getattr(unread, "status", None)
            if status == 401 and not signed_in_again:
                # A rebuild can outlast the session of the system administrator who started it.
                admin, signed_in_again = sign_in(), True
                continue
            if status is not None and status < 500:
                refusal = in_force.sentence(unread.body)
                raise RebuildRefused(f"{OVERVIEW}: the wiki refused ({status}): {refusal}") from unread
            cause = f"the wiki answered {status}" if status else f"the wiki could not be reached: {unread!r}"
            if (now := f"The indexing overview could not be read ({cause}). It is read again until it can.") != said:
                say(f"{_clock()} {now}")
                said = now
            sleep(EVERY)
            continue
        signed_in_again = False
        for hub in _rebuilding(overview):
            # While a hub has a version left, those done and those left are all its versions but the ones whose
            # rebuild failed: the fewer they are than they were, the more failed.
            done, counted = hub["rebuild"]["done"], hub["rebuild"]["done"] + hub["rebuild"]["left"]
            seen = hubs.setdefault(hub["id"], {"name": hub["name"], "most": counted})
            seen |= {"most": max(seen["most"], counted), "counted": counted, "done": done}
        failed = "; ".join(
            f"{seen['name']}: the rebuild of {_versions(seen['most'] - seen['counted'])} failed"
            for seen in hubs.values()
            if seen["most"] > seen["counted"]
        )
        if (now := progress(overview) + (f" {failed}." if failed else "")) != said:
            say(f"{_clock()} {now}")
            said = now
        if not _rebuilding(overview):
            not_rebuilt = sum(seen["most"] - seen["counted"] for seen in hubs.values())
            return {
                "work_done_at": _now(),
                "versions_not_rebuilt": not_rebuilt,
                # A hub with no version left shows no rebuild: the versions it had left when last read, and those of
                # a hub never read with one, ended done or failed without the overview showing which.
                "versions_ended_unseen": max(0, versions - not_rebuilt - sum(seen["done"] for seen in hubs.values())),
                "failed": failed,
            }
        sleep(EVERY)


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


def taken_over(kept_by_a_run: Path, set_for_the_run: dict, at_commit: str) -> dict:
    """The rebuild the file `kept_by_a_run` says an earlier run made, as the rebuild of a run whose indexing settings
    are `set_for_the_run`, with what the run that made it changed for it; refused unless its work was done, the
    overview showed no version of it to fail, it was made at `at_commit` and under the same indexing settings."""
    try:
        earlier = in_force.kept(kept_by_a_run)
        made_under = earlier["wiki_wide_settings"]["indexing"]
    except (OSError, ValueError, KeyError, TypeError) as unread:
        said = f"--taken-from {kept_by_a_run} is not a file a run with a rebuild kept: {unread!r}"
        raise RebuildRefused(said) from unread
    if not (rebuild := earlier.get("rebuild")):
        raise RebuildRefused(f"--taken-from {kept_by_a_run} says of no rebuild of the search index")
    if why := in_force.why_not_rebuilt(rebuild):
        raise RebuildRefused(f"--taken-from {kept_by_a_run} says that {why}. Start a rebuild for this run")
    if rebuild.get("commit") != at_commit:
        raise RebuildRefused(
            f"--taken-from {kept_by_a_run}: its rebuild was made at commit {rebuild.get('commit')}, not {at_commit}, "
            "which may cut passages otherwise. Start a rebuild for this run"
        )
    if differences := in_force.differences(made_under, set_for_the_run):
        raise RebuildRefused(
            f"--taken-from {kept_by_a_run}: its rebuild was made under other indexing settings than this run's "
            f"({'; '.join(differences)}). Start a rebuild for this run"
        )
    made_for = {name: earlier[name] for name in ("in_force_at", "named_settings", "named_settings_before")}
    # A rebuild taken over before says what the run that made it changed.
    return {**rebuild, "taken_over_from": rebuild.get("taken_over_from", made_for)}


def add_command(commands, *, root: Path, evaluation: Path, commit: Callable[[], str]) -> None:
    """The `rebuild-search-index` command; `commit` gives the commit the harness runs on."""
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
        "--taken-from",
        help="the file an earlier run with a rebuild kept: no rebuild is started, and the one that run made at this "
        "commit and under the same indexing settings is taken over as this run's",
    )
    add_connection(made, root)
    made.add_argument("--fixture", default=str(evaluation / "fixture" / "fixture.toml"))
    made.set_defaults(command_function=partial(_command, commit=commit))


def _command(args, *, commit: Callable[[], str]) -> int:
    file, say = Path(args.in_force), partial(print, flush=True)
    try:
        try:
            set_for_the_run = in_force.kept(file)["wiki_wide_settings"]["indexing"]
        except (OSError, ValueError, KeyError, TypeError) as unread:
            raise RebuildRefused(f"--in-force {file} is not a file `settings --out` wrote: {unread!r}") from unread
        earlier = taken_over(Path(args.taken_from), set_for_the_run, commit()) if args.taken_from else None
        wiki = wiki_of(args)
        sign_in = partial(in_force.system_administrator, wiki, Path(args.fixture))
        admin = sign_in()
        now = in_force.asked(admin.get, in_force.GROUPS["indexing"])
        if differences := in_force.differences(set_for_the_run, now):
            raise RebuildRefused(
                f"The indexing settings in force are not those the run was set to ({'; '.join(differences)}), so no "
                "rebuild was started. Set the run's settings again (`settings`)"
            )
        if earlier:
            in_force.told(file, rebuild=earlier)
            say(
                f"No rebuild was started: the one started at {earlier['started_at']}, whose work was done at "
                f"{earlier['work_done_at']}, is taken over from {args.taken_from}: {file}"
            )
            return 0
        rebuild = {"commit": commit(), **start(admin, say)}
        # At once: what was started is the run's whatever becomes of the wait for it.
        in_force.told(file, rebuild=rebuild)
        say(f"{_clock()} A rebuild of the search index was started for {_versions(rebuild['versions'])}.")
        rebuild |= wait(admin, sign_in, rebuild["versions"], wiki.sleep, say)
        failed = rebuild.pop("failed")
        in_force.told(file, rebuild=rebuild)
        if failed:
            raise RebuildRefused(
                f"{failed}. Such a version answers from its passages cut before the rebuild, so nothing is asked. "
                f"The indexing overview names no cause; what was done is in {file}"
            )
    except (RebuildRefused, in_force.SettingsRefused) as refused:
        print(f"The run stopped: {refused}", file=sys.stderr)
        return 1
    say(f"The rebuild's work is done in every hub: {file}")
    return 0
