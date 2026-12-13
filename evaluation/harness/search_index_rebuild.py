"""A rebuild of the search index for a run (spec: complex questions, "The run as one command on Linux"): started as a
system administrator once the run's settings are in force, and waited for until its work is done in every hub, so
that every question of the run is answered from passages cut under the run's indexing settings.

    uv run python -m evaluation.harness rebuild-search-index --in-force in_force.json [--taken-from <kept file>]
            [--psql <command>]

`--in-force` is the file `settings --out` wrote. A rebuild is started only while the indexing settings in force are
those the file says the run was set to: the passages are cut by them. A start the wiki refuses by a limit (a rebuild
is started once in ten minutes from one network address) is waited out for as long as the wiki says and sent again,
as the harness's client does with every request. The wait reads the indexing overview every `EVERY` seconds and has
no time limit of its own: the work is done when the overview shows no hub with a rebuild left. Whenever what it shows
changes, the command prints how far the rebuild has come, with every cause of delay the overview names: a hub without
its embedding model, the causes of delayed versions, and a version delayed for longer than the wiki-wide setting. A
reading the wiki does not answer is made again, and a session that ended is signed in again: the rebuild goes on in
the wiki whatever becomes of the wait.

The file is told of the rebuild (`rebuild`) as soon as it is started (`commit`, `uncommitted_outside_evaluation`,
`started_at`, `versions`), and again once its work is done (`work_done_at`, `versions_not_rebuilt`); `ask --in-force`
keeps that in the run folder. A version whose rebuild failed answers from its old passages. The indexing overview
shows it only while its hub has a version left: such a version leaves those left without entering those done, and the
command prints it then. A hub with no version left shows no rebuild at all, so the overview alone cannot tell a
rebuild that failed for a hub's last version from one that failed for none. The command therefore counts the rebuilds
of a version that ended failed in the installation's database (`FAILED`, given to `--psql`, as the check of the
expected quotes reads the passages), before the start and once the work is done: those between the two are this
rebuild's (`versions_not_rebuilt`). Where there is one the command ends with 1, as after any refusal, so that the run
asks nothing. A count that cannot be made stops the run too: before the start no rebuild is started, and after the
work is done the file says when it was done and not for how many versions it failed, which nothing is asked under.

With `--taken-from`, the file a run with a rebuild kept, no rebuild is started: the rebuild that run made is taken
over as this run's, with what that run changed for it (`taken_over_from`: its named settings and their values
before) and the commit of the run that takes it over (`taken_over_at_commit`), for the run of a second question file
or one repeated after its check of the expected quotes failed. It is taken over only when its work was done and
failed for no version, the indexing settings then are those of this run, and the checkout, as it is, differs from the
commit the rebuild was made at in the evaluation folder alone: an installation is built from the files outside that
folder and cuts passages by them, while a question file given the new cut of its evidence is another commit that cuts
none otherwise. A rebuild made from files outside that folder that no commit held is not taken over: what cut its
passages cannot be compared. What was saved or indexed since is not known to the command.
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
from evaluation.harness.state_check import DEFAULT_PSQL, PsqlFailed, run_psql

START = "/admin/reindex"
OVERVIEW = "/admin/indexing"
# How many seconds pass between two readings of the indexing overview.
EVERY = 30.0
# How many rebuilds of a version the installation's database holds as failed, of every rebuild it ever made: the
# work of a rebuild stays as it ended, so those between two counts are the ones that failed between them.
FAILED = "SELECT count(*) FROM indexing_work WHERE rebuild AND state = 'failed'"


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


def failed_rebuilds(psql: str) -> int:
    """How many rebuilds of a version the installation's database holds as failed, counted by the command `psql`; a
    count that cannot be made is the run's refusal."""
    try:
        return int(run_psql(FAILED, psql).strip())
    except (PsqlFailed, OSError, ValueError) as uncounted:
        said = f"The rebuilds that failed could not be counted in the installation's database: {uncounted}"
        raise RebuildRefused(said) from uncounted


def wait(
    admin: Session, sign_in: Callable[[], Session], sleep: Callable[[float], None], say: Callable[[str], None]
) -> dict[str, object]:
    """Waits until the indexing overview, read as `admin` every `EVERY` seconds, shows no hub with a rebuild left:
    when that was (`work_done_at`), for how many versions the overview showed the rebuild to fail (`shown_to_fail`,
    and `failed`: the same said by hub). The overview does not show a version that failed as the last one left of its
    hub. No time limit; `say` is given how far the rebuild has come whenever that changes. A reading the wiki does
    not answer is made again after the same wait, for as long as it takes: the rebuild goes on in the wiki all the
    while. A session that ended is signed in again by `sign_in`; any other refusal of a reading is the run's."""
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
            counted = hub["rebuild"]["done"] + hub["rebuild"]["left"]
            seen = hubs.setdefault(hub["id"], {"name": hub["name"], "most": counted})
            seen |= {"most": max(seen["most"], counted), "counted": counted}
        failed = "; ".join(
            f"{seen['name']}: the rebuild of {_versions(seen['most'] - seen['counted'])} failed"
            for seen in hubs.values()
            if seen["most"] > seen["counted"]
        )
        if (now := progress(overview) + (f" {failed}." if failed else "")) != said:
            say(f"{_clock()} {now}")
            said = now
        if not _rebuilding(overview):
            shown_to_fail = sum(seen["most"] - seen["counted"] for seen in hubs.values())
            return {"work_done_at": _now(), "shown_to_fail": shown_to_fail, "failed": failed}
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


def taken_over(
    kept_by_a_run: Path, set_for_the_run: dict, at_commit: str, differing: Callable[[str], list[str]]
) -> dict:
    """The rebuild the file `kept_by_a_run` says an earlier run made, as the rebuild of a run at `at_commit` whose
    indexing settings are `set_for_the_run`, with what the run that made it changed for it; refused unless its work
    was done and failed for no version, it was made under the same indexing settings and the checkout differs from
    the commit it was made at in the evaluation folder alone. `differing` gives the files outside that folder in
    which the checkout differs from a commit."""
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
    made_at = f"--taken-from {kept_by_a_run}: its rebuild was made at commit {rebuild.get('commit')}"
    # A file that does not say is read as one that says so.
    if rebuild.get("uncommitted_outside_evaluation", True):
        raise RebuildRefused(
            f"{made_at} with changes outside the evaluation folder that no commit holds, so what cut its passages "
            "cannot be compared with this checkout. Start a rebuild for this run"
        )
    try:
        differs_in = differing(str(rebuild.get("commit")).removesuffix("-dirty"))
    except ValueError as unknown:
        raise RebuildRefused(f"{made_at}, which this checkout does not know. Start a rebuild for this run") from unknown
    if differs_in:
        files = ", ".join(differs_in[:5]) + (f" and {len(differs_in) - 5} more" if len(differs_in) > 5 else "")
        raise RebuildRefused(
            f"{made_at}, and this checkout, at {at_commit}, differs from that commit outside the evaluation folder "
            f"({files}), which may cut passages otherwise. Start a rebuild for this run"
        )
    if differences := in_force.differences(made_under, set_for_the_run):
        raise RebuildRefused(
            f"--taken-from {kept_by_a_run}: its rebuild was made under other indexing settings than this run's "
            f"({'; '.join(differences)}). Start a rebuild for this run"
        )
    made_for = {name: earlier[name] for name in ("in_force_at", "named_settings", "named_settings_before")}
    # A rebuild taken over before says what the run that made it changed.
    return {**rebuild, "taken_over_from": rebuild.get("taken_over_from", made_for), "taken_over_at_commit": at_commit}


def add_command(
    commands, *, root: Path, evaluation: Path, commit: Callable[[], str], differing: Callable[[str], list[str]]
) -> None:
    """The `rebuild-search-index` command; `commit` gives the commit the harness runs on, and `differing` the files
    outside the evaluation folder in which the checkout, as it is, differs from a commit."""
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
        help="the file an earlier run with a rebuild kept: no rebuild is started, and the one that run made under the "
        "same indexing settings is taken over as this run's, where the checkout differs from the commit it was made "
        "at in the evaluation folder alone",
    )
    made.add_argument(
        "--psql",
        default=DEFAULT_PSQL,
        help="the command the count of the rebuilds that failed is given to, before the start and once the work is "
        "done",
    )
    add_connection(made, root)
    made.add_argument("--fixture", default=str(evaluation / "fixture" / "fixture.toml"))
    made.set_defaults(command_function=partial(_command, commit=commit, differing=differing))


def _command(args, *, commit: Callable[[], str], differing: Callable[[str], list[str]]) -> int:
    file, say = Path(args.in_force), partial(print, flush=True)
    try:
        try:
            set_for_the_run = in_force.kept(file)["wiki_wide_settings"]["indexing"]
        except (OSError, ValueError, KeyError, TypeError) as unread:
            raise RebuildRefused(f"--in-force {file} is not a file `settings --out` wrote: {unread!r}") from unread
        earlier = (
            taken_over(Path(args.taken_from), set_for_the_run, commit(), differing) if args.taken_from else None
        )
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
        # Before the start: a count that cannot be made stops the run while nothing is rebuilt yet.
        failed_before = failed_rebuilds(args.psql)
        made_from = {"commit": commit(), "uncommitted_outside_evaluation": bool(differing("HEAD"))}
        rebuild = {**made_from, **start(admin, say)}
        # At once: what was started is the run's whatever becomes of the wait for it.
        in_force.told(file, rebuild=rebuild)
        say(f"{_clock()} A rebuild of the search index was started for {_versions(rebuild['versions'])}.")
        waited = wait(admin, sign_in, wiki.sleep, say)
        rebuild["work_done_at"] = waited["work_done_at"]
        # When the work was done is the run's whatever becomes of the count.
        in_force.told(file, rebuild=rebuild)
        # The overview shows no version that failed as the last one left of its hub; the database holds each.
        failed_since = failed_rebuilds(args.psql) - failed_before
        rebuild["versions_not_rebuilt"] = max(failed_since, waited["shown_to_fail"])
        in_force.told(file, rebuild=rebuild)
        if not_rebuilt := rebuild["versions_not_rebuilt"]:
            raise RebuildRefused(
                f"The rebuild of {_versions(not_rebuilt)} failed (in the installation's database {failed_since} "
                f"ended failed since the start; the indexing overview showed: {waited['failed'] or 'none of them'}). "
                "Such a version answers from its passages cut before the rebuild, so nothing is asked. The indexing "
                f"overview names no cause; what was done is in {file}"
            )
    except (RebuildRefused, in_force.SettingsRefused) as refused:
        print(f"The run stopped: {refused}", file=sys.stderr)
        return 1
    say(f"The rebuild's work is done in every hub: {file}")
    return 0
