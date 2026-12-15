"""What is in force for a run (spec: complex questions, "The run as one command on Linux", "The run's folder"): the
wiki-wide settings the run names and its two limits, relevance and checking, set as a system administrator before
anything is asked, and every wiki-wide setting and both limits as the wiki then holds them, written to a file that
`ask --in-force` keeps in the run's folder.

    uv run python -m evaluation.harness settings --relevance-limit 0.31 --checking-limit 0.62
            [--setting sentences_given=12] [--setting neighbours_each_side=1] [--setting passage_overlap_tokens=0]
            --out in_force.json

A wiki-wide setting is named by its name alone, of the assistant or of indexing: the group it belongs to is the one
whose settings, as the wiki lists them, hold that name, so a setting a later candidate adds is set with no change
here. The wiki takes a group only as a whole, and drops a name it does not know without a word: a name neither group
holds is refused here, before anything is changed, and so is a limit that is no number from 0 to 1. Every other group
of the administration page (`ONLY_READ`: the usage limits, which decide whether a question is refused, among them) is
only read and written as it is; of the mail settings the wiki gives no password. The limits are kept with the models,
not with the wiki-wide settings: each is entered by its own route and read back from the installation's reranking or
checking model. Every run names and enters its own two limits, so a limit measured for a candidate that is not kept
does not stay in force. A refusal ends the command with 1, so that the run asks nothing, and writes no file. The
indexing settings are set first: the wiki refuses a group as a whole, so a passage overlap outside its bounds, or not
smaller than the passage size, is refused by the wiki's own rule before anything is changed. A refusal by the wiki
after a change (the second group, a limit) puts each group changed before it back as it was read, so that no version
is indexed, and nothing answered, under a setting of a run that asked nothing; the command says what it put back. A
limit is not read before it is entered: one entered before the refusal stays in force, as does a group that could
not be put back, and the command names both.

The file also says what the run changed: beside each named setting's value (`named_settings`) the value it had before
(`named_settings_before`). The commands that follow `settings` in a run with a rebuild of the search index tell the
file what they did (`told`, `ALSO_KEPT`): the rebuild and when its work was done (search_index_rebuild.py), and the
result of each check of the expected quotes made after it, by question file (`checked`, expected_quotes.py).
`ask --in-force` keeps all of it, and asks nothing while the file says that the rebuild failed for a version, does not
say for how many it failed, or says that a check failed (`why_nothing_is_asked`).
"""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from typing import Any
from pathlib import Path

import httpx

from evaluation.harness.api import ApiError, Session, Wiki
from evaluation.harness.cli import add_connection, admin_password, wiki_of
from evaluation.harness.fixture import load_fixture

# The groups of wiki-wide settings a run can name a setting of, each read and set as a whole at its path, in the order
# they are set. Indexing first: the wiki refuses a group whole, so a passage overlap outside its bounds or not smaller
# than the passage size is refused by the wiki's own rule before anything of the run is changed.
GROUPS = {"indexing": "/admin/indexing-settings", "assistant": "/admin/assistant"}
# Every other group of wiki-wide settings of the administration page, each only read at its path: a run sets none of
# them, and its folder says what each held.
ONLY_READ = {
    "usage_limits": "/admin/usage-limits",
    "request_limit": "/admin/request-limit",
    "attachment_limits": "/admin/attachment-limits",
    "question_records_period": "/admin/question-records-period",
    "period_of_restoring": "/admin/period-of-restoring",
    "link_lifetimes": "/admin/link-lifetimes",
    "link_interval": "/admin/link-interval",
    "sessions": "/admin/sessions",
    "two_step_sign_in": "/admin/two-step-sign-in",
    "lockout": "/admin/lockout",
    "password_rule": "/admin/password-rule",
    "mail": "/admin/mail",
}
# The purpose of the model each limit is kept with, as the list of providers names it.
MODEL_OF_LIMIT = {"relevance": "reranking", "checking": "verification"}
# What `ask --in-force` keeps of the file in the run's folder.
KEPT = ("in_force_at", "named_settings", "named_settings_before", "wiki_wide_settings", "limits")
# What the file is told once the settings are in force, by the command that did it, and `ask --in-force` keeps too
# where the file holds it: that the search index was rebuilt and when the rebuild's work was done
# (search_index_rebuild.py), and the result of each check of the expected quotes made after it, one of each question
# file checked (expected_quotes.py).
ALSO_KEPT = ("rebuild", "expected_quotes_checks")
# What of it must be in force still when a run is gone on with (`ask --resume`).
COMPARED = ("wiki_wide_settings", "limits")


class SettingsRefused(RuntimeError):
    """The run's wiki-wide settings or limits cannot be set as it names them: nothing may be asked."""


def named_settings(entries: list[str]) -> dict[str, object]:
    """The settings a run names, from its `NAME=VALUE` entries: a whole number, a number, true or false as such, any
    other value as text. An entry without a value, or a name given twice, is refused."""
    named = {}
    for entry in entries:
        name, equals, value = entry.partition("=")
        if not (name and equals and value):
            raise SettingsRefused(f"--setting {entry}: a wiki-wide setting is given as NAME=VALUE")
        if name in named:
            raise SettingsRefused(f"--setting {name} is given twice")
        try:
            named[name] = json.loads(value)
        except ValueError:
            named[name] = value
    return named


def enter(admin: Session, named: dict[str, object], limits: dict[str, float]) -> dict:
    """Sets the wiki-wide settings `named` and the two `limits` as the system administrator `admin`; every wiki-wide
    setting and both limits as then in force, and the value each named setting had before. A name that not exactly
    one of `GROUPS` holds is refused before anything is changed; a value the wiki refuses, or does not hold
    afterwards, is refused with what the wiki said, the groups changed before it put back (`_put_back`)."""
    for which, limit in limits.items():
        if not 0 <= limit <= 1:
            raise SettingsRefused(f"The {which} limit is a number from 0 to 1, not {limit}")
    in_force = {group: asked(admin.get, path) for group, path in (GROUPS | ONLY_READ).items()}
    for name in named:
        holders = [group for group in GROUPS if name in in_force[group]]
        if len(holders) != 1:
            # A group a run only reads counts where neither of the two holds the name.
            only_read = [f"{group}, which a run does not set" for group in ONLY_READ if name in in_force[group]]
            holders = holders or only_read
            known = "; ".join(f"of {group}: {', '.join(in_force[group])}" for group in GROUPS)
            raise SettingsRefused(
                f"{name} is a wiki-wide setting of {' and of '.join(holders) or 'no group'}. A run names a setting, "
                f"{known}"
            )
    before = {name: in_force[group][name] for name in named for group in GROUPS if name in in_force[group]}
    # What the wiki took so far: each group changed, as it was read before, and each limit entered.
    as_read, limits_entered, entered = {}, [], {}
    try:
        for group, path in GROUPS.items():
            mine = {name: value for name, value in named.items() if name in in_force[group]}
            if mine:
                read = in_force[group]
                in_force[group] = asked(admin.put, path, json=read | mine)
                as_read[group] = read
                _held(mine, in_force[group])
        for which, limit in limits.items():
            providers = asked(admin.put, f"/admin/limits/{which}", json={"limit": limit})
            limits_entered.append(f"the {which} limit = {limit}")
            entered[which] = _limit(providers, MODEL_OF_LIMIT[which])
            _held({f"the {which} limit": limit}, {f"the {which} limit": entered[which]["limit"]})
    except SettingsRefused as refused:
        if not (as_read or limits_entered):
            raise
        after = _put_back(admin, named, as_read, limits_entered)
        raise SettingsRefused(f"{str(refused).rstrip('.')}. {after}") from refused
    return {
        "named_settings": named,
        "named_settings_before": before,
        "wiki_wide_settings": in_force,
        "limits": entered,
    }


def _put_back(admin: Session, named: dict[str, object], as_read: dict[str, dict], limits_entered: list[str]) -> str:
    """Puts each group of wiki-wide settings a refused run changed back as it was read before (`as_read`), so that
    nothing is indexed or answered under a setting of a run that asked nothing: what was put back and what stays in
    force, in a sentence or two. A limit is not read before it is entered, so one of `limits_entered` stays."""
    put_back, left, why = [], [], ""
    for group, read in as_read.items():
        mine = [name for name in named if name in read]
        try:
            asked(admin.put, GROUPS[group], json=read)
            put_back += [f"{name} = {json.dumps(read[name])} ({group})" for name in mine]
        except SettingsRefused as kept:
            left += [f"{name} = {json.dumps(named[name])} ({group})" for name in mine]
            why = f" (a setting could not be put back: {str(kept).rstrip('.')})"
    said = []
    if put_back:
        said.append(f"Put back as it was before the run: {'; '.join(put_back)}")
    if left + limits_entered:
        said.append(f"Changed before that and left in force: {'; '.join(left + limits_entered)}{why}")
    return ". ".join(said)


def system_administrator(wiki: Wiki, fixture: Path) -> Session:
    """The first system administrator of the fixture at `fixture`, signed in to `wiki`; a refusal as the run's."""
    email = load_fixture(Path(fixture)).first_system_administrator.email
    return asked(lambda path: wiki.sign_in(email, admin_password(email)), "/auth/token")


def kept(path: Path) -> dict:
    """What the file `settings --out` wrote says was in force, and what it was told since (`ALSO_KEPT`), as a run's
    folder keeps it."""
    written = json.loads(Path(path).read_text(encoding="utf-8"))
    return {name: written[name] for name in KEPT} | {name: written[name] for name in ALSO_KEPT if name in written}


def told(path: Path, **more) -> None:
    """Adds `more` to the file `settings --out` wrote: what else was done for the run before it is asked, by the names
    of `ALSO_KEPT`."""
    written = json.loads(Path(path).read_text(encoding="utf-8"))
    Path(path).write_text(json.dumps(written | more, indent=2, ensure_ascii=False), encoding="utf-8")


def checked(path: Path, result: dict) -> None:
    """Tells the file `settings --out` wrote the `result` of a check of the expected quotes of one question file: in
    place of an earlier result of the same file, else after those of the other files, so that a check that failed is
    never replaced by the check of another file."""
    checks = json.loads(Path(path).read_text(encoding="utf-8")).get("expected_quotes_checks", [])
    earlier = [at for at, check in enumerate(checks) if check["questions"] == result["questions"]]
    at = earlier[0] if earlier else len(checks)
    told(path, expected_quotes_checks=[*checks[:at], result, *checks[at + 1 :]])


def why_not_rebuilt(rebuild: dict) -> str | None:
    """Why the search index is not known to be cut under a run's settings throughout after the `rebuild` a file says
    of: its work was not waited for to its end, the versions it failed for were not counted, or it failed for a
    version. Nothing for a rebuild whose work was done for every version."""
    if "work_done_at" not in rebuild:
        return (
            f"a rebuild of the search index was started at {rebuild.get('started_at')} and its work was not waited "
            "for to its end"
        )
    if "versions_not_rebuilt" not in rebuild:
        return (
            f"the work of a rebuild of the search index was done at {rebuild['work_done_at']}, but the versions whose "
            "rebuild failed could not be counted: the search index is not known to be cut under the run's settings "
            "throughout"
        )
    if count := rebuild.get("versions_not_rebuilt"):
        return (
            f"the rebuild of {count} version{'' if count == 1 else 's'} failed: the search index is not cut under "
            "the run's settings throughout"
        )
    return None


def why_nothing_is_asked(kept_of_the_file: dict) -> str | None:
    """Why no question may be asked under what the file says (`kept`): a rebuild of the search index whose work was
    not waited for to its end, whose failures were not counted or that failed for a version, or a check of the
    expected quotes that failed. Nothing for a file that says neither."""
    if (rebuild := kept_of_the_file.get("rebuild")) and (why := why_not_rebuilt(rebuild)):
        return why
    failed = [check for check in kept_of_the_file.get("expected_quotes_checks", []) if not check["passed"]]
    if failed:
        files = "; ".join(f"{check['questions']} ({len(check['refused'])} refused)" for check in failed)
        return (
            f"the check of the expected quotes failed after the rebuild of the search index: {files}. Add the new cut "
            "of the same evidence beside the old and check again (`expected-quotes --check --in-force`)"
        )
    return None


def differences(then: dict, now: dict) -> list[str]:
    """Each value that `then` and `now`, two of what was in force, do not both hold alike, by its place: "<group or
    limit>.<name>: <value> then, <value> now"."""
    before, after = dict(_by_place(then)), dict(_by_place(now))
    return [
        f"{place}: {json.dumps(before.get(place))} then, {json.dumps(after.get(place))} now"
        for place in sorted(before.keys() | after.keys())
        if before.get(place) != after.get(place)
    ]


def _by_place(values: dict, within: str = "") -> Iterator[tuple[str, Any]]:
    for name, value in values.items():
        if isinstance(value, dict):
            yield from _by_place(value, f"{within}{name}.")
        else:
            yield f"{within}{name}", value


def asked(send: Callable[..., Any], path: str, **kwargs: Any) -> Any:
    """What the wiki answered; its refusal as the run's, with the sentence it gave, and so a wiki that cannot be
    reached."""
    try:
        return send(path, **kwargs)
    except ApiError as refused:
        raise SettingsRefused(f"{path}: the wiki refused ({refused.status}): {sentence(refused.body)}") from refused
    except httpx.TransportError as unreached:
        raise SettingsRefused(f"{path}: the wiki could not be reached: {unreached!r}") from unreached


def sentence(body: str) -> str:
    """The sentence of a refusal: its `detail`, or the message of each part of it."""
    try:
        detail = json.loads(body)["detail"]
    except (ValueError, KeyError, TypeError):
        return body
    if isinstance(detail, list):
        return " ".join(str(part.get("msg", part)) if isinstance(part, dict) else str(part) for part in detail)
    return str(detail)


def _held(wanted: dict[str, object], held: dict[str, object]) -> None:
    """Refuses when the wiki does not hold a value as the run named it; a number may come back a hair off."""
    for name, value in wanted.items():
        numbers = all(isinstance(one, (int, float)) and not isinstance(one, bool) for one in (value, held[name]))
        if not (math.isclose(value, held[name], rel_tol=1e-9) if numbers else held[name] == value):
            raise SettingsRefused(f"{name} was set to {value!r}, but the wiki holds {held[name]!r}")


def _limit(providers: list[dict], purpose: str) -> dict:
    """The limit the installation's default model of `purpose` holds, with the model and its provider."""
    for provider in providers:
        for model in provider["models"]:
            if model["purpose"] == purpose and model["default"]:
                return {"limit": model["limit"], "provider": provider["name"], "model": model["name"]}
    raise SettingsRefused(f"The wiki lists no default {purpose} model that holds the limit")


def add_command(commands, *, root: Path, evaluation: Path) -> None:
    """The `settings` command."""
    made = commands.add_parser("settings", help="set a run's wiki-wide settings and its two limits, and write them")
    made.add_argument(
        "--setting",
        action="append",
        default=[],
        metavar="NAME=VALUE",
        help="a wiki-wide setting of the run, of the assistant or of indexing, by its name; any number of them",
    )
    made.add_argument("--relevance-limit", type=float, required=True, help="the run's relevance limit, from 0 to 1")
    made.add_argument("--checking-limit", type=float, required=True, help="the run's checking limit, from 0 to 1")
    made.add_argument("--out", required=True, help="the file written: what is then in force, for `ask --in-force`")
    add_connection(made, root)
    made.add_argument("--fixture", default=str(evaluation / "fixture" / "fixture.toml"))
    made.set_defaults(command_function=_command)


def _command(args) -> int:
    limits = {"relevance": args.relevance_limit, "checking": args.checking_limit}
    try:
        named = named_settings(args.setting)
        admin = system_administrator(wiki_of(args), Path(args.fixture))
        written = {"in_force_at": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}", **enter(admin, named, limits)}
    except SettingsRefused as refused:
        print(f"The run stopped: {refused}", file=sys.stderr)
        return 1
    Path(args.out).write_text(json.dumps(written, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"In force: {args.out}")
    return 0
