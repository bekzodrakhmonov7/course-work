"""A rebuild of the search index for a run: started as a system administrator once the run's indexing settings are in
force, and waited for until its work is done in every hub. The command `rebuild-search-index` through the harness's
entry point, against an invented installation that answers the start and the indexing overview as the test says and
counts, as its database, the rebuilds that failed; and a file as `settings --out` writes it. The harness runs on a
checkout made for the test, by git itself."""

import json
import subprocess
from pathlib import Path

import httpx
import pytest

from evaluation.harness import __main__ as harness
from evaluation.harness import search_index_rebuild
from evaluation.harness.api import Wiki
from evaluation.harness.state_check import DEFAULT_PSQL, PsqlFailed

ADMINISTRATOR = "admin@kestrava.example"
PASSWORD = "the first system administrator's password"
INDEXING = {
    "delay_notice_minutes": 15, "most_waiting_versions": 100, "passage_size_tokens": 500, "passage_overlap_tokens": 0,
}
# The file of the settings command once a run set its passage overlap to 0: what the rebuild is started under.
IN_FORCE = {
    "in_force_at": "2026-12-13T20:00:00Z",
    "named_settings": {"passage_overlap_tokens": 0},
    "named_settings_before": {"passage_overlap_tokens": 50},
    "wiki_wide_settings": {"indexing": INDEXING, "assistant": {"sentences_given": 10}},
    "limits": {"relevance": {"limit": 0.31}, "checking": {"limit": 0.62}},
}
STARTED = (202, {"versions": 3}, {})
# The wiki's refusal of a second start within ten minutes: that of its limit per network address.
COUNTED = "psql: the rebuilds that failed counted"
REFUSED_FOR_SEVEN_MINUTES = (
    429,
    {"detail": "Too many requests from your network. Try again at 20:10 UTC.", "code": "address_rate",
     "retry_at": "2026-12-13T20:10:00Z"},
    {"retry-after": "420"},
)


# A file of the wiki, by which an installation cuts passages, and a question file of the evaluation folder.
OF_THE_WIKI = "course_work/passages.py"
QUESTION_FILE = "evaluation/questions/questions.toml"


def git(checkout: Path, *arguments: str) -> str:
    """What git prints of `arguments` in `checkout`, whatever this computer's own settings of git are."""
    author = ["-c", "user.name=The thesis author", "-c", "user.email=author@kestrava.example"]
    done = subprocess.run(
        ["git", *author, "-c", "commit.gpgsign=false", *arguments], cwd=checkout, capture_output=True, text=True,
        check=True,
    )
    return done.stdout.strip()


def changed(checkout: Path, file: str, *, committed: bool) -> None:
    """A line more in `file` of the checkout, a new file where it has none of the name; `committed` or left so."""
    (checkout / file).parent.mkdir(parents=True, exist_ok=True)
    with (checkout / file).open("a", encoding="utf-8") as lines:
        lines.write("# One line more.\n")
    if committed:
        git(checkout, "add", file)
        git(checkout, "commit", "--quiet", "--message", f"{file} changed")


@pytest.fixture
def checkout(tmp_path, monkeypatch) -> Path:
    """The checkout the harness runs on, in place of this repository: a file of the wiki and a question file at one
    commit, and nothing changed since."""
    root = tmp_path / "checkout"
    root.mkdir()
    git(root, "init", "--quiet")
    changed(root, OF_THE_WIKI, committed=True)
    changed(root, QUESTION_FILE, committed=True)
    monkeypatch.setattr(harness, "ROOT", root)
    return root


def hub(name: str, done: int | None = None, left: int | None = None, **more) -> dict:
    """A hub as the indexing overview shows it: its rebuild `done` and `left`, or no rebuild in progress."""
    return {
        "id": f"id-of-{name}", "name": name, "waiting": 0, "delayed": 0, "delay_reasons": [],
        "oldest_delayed_saved_at": None, "rebuild": None if left is None else {"done": done, "left": left},
        "without_embedding_model": False, **more,
    }


def overview(*hubs: dict, delayed_too_long: bool = False) -> dict:
    return {"hubs": list(hubs), "delayed_too_long": delayed_too_long, "delay_notice_minutes": 15}


class Installation:
    """Just enough of a wiki for a system administrator to rebuild its search index: the indexing settings in force,
    the start of a rebuild and the indexing overview, each answered in turn as the test says; and of its database for
    psql to count the rebuilds that failed."""

    def __init__(self):
        self.indexing = dict(INDEXING)
        # What each start is answered with, in turn: (status, body, headers).
        self.starts = [STARTED]
        # What the indexing overview shows each time it is read, in turn; the last one from then on. In place of an
        # overview: an error of the connection, raised, or the status of a refusal.
        self.overviews = [overview(hub("H1"), hub("H2"))]
        # How many rebuilds of a version the database holds as failed each time psql counts them, in turn; the last
        # one from then on. In place of a count: the error psql ends with.
        self.failed_rebuilds = [0]
        # The command each count was given to.
        self.psql_commands = []
        # How often the system administrator signed in.
        self.signed_in = 0
        # Every request of the system administrator, every count by psql and every wait of the command, in order.
        self.happened = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path.removeprefix("/api"), request.method
        if (method, path) == ("POST", "/auth/token"):
            form = dict(pair.split("=") for pair in request.content.decode().split("&"))
            if form["password"].replace("+", " ").replace("%27", "'") != PASSWORD:
                return httpx.Response(401, json={"detail": "Incorrect email or password."})
            email = form["username"].replace("%40", "@")
            self.signed_in += 1
            return httpx.Response(200, json={}, headers={"set-cookie": f"session={email}; Path=/"})
        who = request.headers.get("cookie", "").removeprefix("session=")
        assert who == ADMINISTRATOR, f"{method} {path} by {who or 'nobody'}"
        self.happened.append(f"{method} {path}")
        if (method, path) == ("GET", "/admin/indexing-settings"):
            return httpx.Response(200, json=self.indexing)
        if (method, path) == ("POST", "/admin/reindex"):
            status, body, headers = self.starts.pop(0)
            return httpx.Response(status, json=body, headers=headers)
        if (method, path) == ("GET", "/admin/indexing"):
            shown = self.overviews.pop(0) if len(self.overviews) > 1 else self.overviews[0]
            if isinstance(shown, Exception):
                raise shown
            if isinstance(shown, int):
                return httpx.Response(shown, json={"detail": "The wiki does not answer this now."})
            return httpx.Response(200, json=shown)
        raise AssertionError(f"{method} {path}")

    def counted(self, statement: str, psql: str) -> str:
        """What psql prints of the harness's count of the rebuilds that failed."""
        assert statement == search_index_rebuild.FAILED
        self.happened.append(COUNTED)
        self.psql_commands.append(psql)
        count = self.failed_rebuilds.pop(0) if len(self.failed_rebuilds) > 1 else self.failed_rebuilds[0]
        if isinstance(count, Exception):
            raise count
        return f"{count}\n"

    def slept(self, seconds: float) -> None:
        # The client's spacing of its requests, a thousandth of a second here, is no wait of the command.
        if seconds >= 1:
            self.happened.append(f"waited {seconds:g} s")


@pytest.fixture
def installation(monkeypatch, checkout) -> Installation:
    """The invented installation the command reaches, its first system administrator's password in the environment
    as a run without attendance has it; no wait of the command takes any time."""
    installation = Installation()

    def wiki_of(args, **kwargs) -> Wiki:
        transport = httpx.MockTransport(installation)
        return Wiki("https://wiki.test/api", transport=transport, per_minute=60_000, sleep=installation.slept)

    monkeypatch.setattr(search_index_rebuild, "wiki_of", wiki_of)
    monkeypatch.setattr(search_index_rebuild, "run_psql", installation.counted)
    monkeypatch.setenv("WIKI_EVAL_ADMIN_PASSWORD", PASSWORD)
    return installation


def rebuilt(tmp_path, *more: str, in_force: dict = IN_FORCE) -> tuple[int, dict]:
    """The command run on the file `settings --out` wrote: its exit code and what the file says afterwards."""
    file = tmp_path / "in_force.json"
    file.write_text(json.dumps(in_force), encoding="utf-8")

    code = harness.main(["rebuild-search-index", "--in-force", str(file), *more])

    return code, json.loads(file.read_text(encoding="utf-8"))


def test_a_rebuild_is_started_as_a_system_administrator_and_waited_for_until_its_work_is_done_in_every_hub(
    tmp_path, installation, checkout
):
    installation.overviews = [
        overview(hub("H1", done=0, left=2), hub("H2", done=0, left=1), hub("H3")),
        overview(hub("H1", done=1, left=1), hub("H2"), hub("H3")),
        overview(hub("H1"), hub("H2"), hub("H3")),
    ]

    code, written = rebuilt(tmp_path)

    assert code == 0
    # Started once, under the indexing settings read just before; the overview read until no hub has a rebuild left.
    # The rebuilds that failed are counted in the database before the start and once the work is done.
    assert installation.happened == [
        "GET /admin/indexing-settings",
        COUNTED,
        "POST /admin/reindex",
        "GET /admin/indexing", "waited 30 s",
        "GET /admin/indexing", "waited 30 s",
        "GET /admin/indexing",
        COUNTED,
    ]
    assert installation.psql_commands == [DEFAULT_PSQL] * 2
    assert set(written["rebuild"]) == {
        "commit", "uncommitted_outside_evaluation", "started_at", "versions", "work_done_at", "versions_not_rebuilt",
    }
    assert written["rebuild"]["versions_not_rebuilt"] == 0
    assert (written["rebuild"]["commit"], written["rebuild"]["versions"]) == (
        git(checkout, "rev-parse", "--short", "HEAD"), 3,
    )
    assert written["rebuild"]["uncommitted_outside_evaluation"] is False
    assert written["rebuild"]["started_at"] <= written["rebuild"]["work_done_at"]
    # The file says all it said before.
    assert {name: written[name] for name in IN_FORCE} == IN_FORCE


def test_a_start_the_wiki_refuses_within_ten_minutes_of_another_is_waited_out_and_tried_again(
    tmp_path, installation, capsys
):
    installation.starts = [REFUSED_FOR_SEVEN_MINUTES, REFUSED_FOR_SEVEN_MINUTES, STARTED]

    code, written = rebuilt(tmp_path)

    assert code == 0
    assert installation.happened[2:7] == [
        "POST /admin/reindex", "waited 420 s", "POST /admin/reindex", "waited 420 s", "POST /admin/reindex",
    ]
    assert written["rebuild"]["versions"] == 3
    # The cause of the wait is printed as the wiki names it.
    assert "Too many requests from your network. Try again at 20:10 UTC." in capsys.readouterr().out


def test_the_wait_prints_how_far_the_rebuild_has_come_and_every_cause_of_delay_the_wiki_names(
    tmp_path, installation, capsys
):
    stopped = [{"reason": "a worker stopped before finishing", "versions": 2}]
    installation.overviews = [
        overview(
            hub("H1", done=1, left=4),
            hub("H2", done=0, left=6, without_embedding_model=True),
            hub("H3", waiting=2, delayed=2, delay_reasons=stopped),
            delayed_too_long=True,
        ),
        overview(hub("H1"), hub("H2", done=0, left=6, without_embedding_model=True), hub("H3")),
        overview(hub("H1"), hub("H2"), hub("H3")),
    ]

    code, _ = rebuilt(tmp_path)

    printed = capsys.readouterr().out.splitlines()
    assert code == 0
    first, second, last = (line for line in printed if "rebuild" in line.lower() and "left" in line)
    assert "10 versions left" in first and "H1: 1 done, 4 left" in first and "H2: 0 done, 6 left" in first
    assert "H2 is without its embedding model" in first
    assert "H3: 2 versions delayed (a worker stopped before finishing)" in first
    assert "delayed for longer than 15 minutes" in first
    assert "6 versions left" in second and "H1" not in second and "H2 is without its embedding model" in second
    assert "no version left" in last


def test_the_wait_has_no_time_limit_of_its_own_and_prints_only_what_has_changed(tmp_path, installation, capsys):
    # A rebuild that does not come forward for a thousand readings of the overview, eight hours of them.
    installation.overviews = [overview(hub("H1", done=0, left=2), hub("H2"))] * 1000 + [overview(hub("H1"), hub("H2"))]

    code, written = rebuilt(tmp_path)

    assert code == 0 and "work_done_at" in written["rebuild"]
    assert installation.happened.count("GET /admin/indexing") == 1001
    assert installation.happened.count("waited 30 s") == 1000
    assert len([line for line in capsys.readouterr().out.splitlines() if "left" in line]) == 2


def test_a_version_whose_rebuild_failed_stops_the_run_once_the_work_is_done_and_the_file_says_how_many(
    tmp_path, installation, capsys
):
    # As the indexing overview shows a version whose rebuild failed: it leaves those left without entering those done.
    installation.overviews = [
        overview(hub("H1", done=0, left=3), hub("H2")),
        overview(hub("H1", done=0, left=2), hub("H2")),
        overview(hub("H1", done=1, left=1), hub("H2")),
        overview(hub("H1"), hub("H2")),
    ]

    code, written = rebuilt(tmp_path)

    printed = capsys.readouterr()
    # The work is waited for to its end, so that the file says when it was done; then nothing is asked.
    assert code == 1
    assert installation.happened.count("GET /admin/indexing") == 4
    assert written["rebuild"]["versions_not_rebuilt"] == 1 and "work_done_at" in written["rebuild"]
    assert "The rebuild's work is done" not in printed.out
    # Said as soon as the overview shows it, and as the cause the run stopped for.
    second = [line for line in printed.out.splitlines() if "2 versions left" in line]
    assert len(second) == 1 and "H1: the rebuild of 1 version failed" in second[0]
    assert printed.err.startswith("The run stopped: ") and "H1: the rebuild of 1 version failed" in printed.err
    assert "passages cut before the rebuild" in printed.err


def test_a_version_whose_rebuild_failed_where_the_overview_shows_none_is_counted_in_the_database_and_stops_the_run(
    tmp_path, installation, capsys
):
    # The last version of H1 failed after the last reading in which H1 had one left: a hub with no version left shows
    # no rebuild, so the overview shows what it shows of a rebuild that failed for none.
    installation.overviews = [
        overview(hub("H1", done=0, left=3), hub("H2")),
        overview(hub("H1", done=1, left=2), hub("H2")),
        overview(hub("H1", done=2, left=1), hub("H2")),
        overview(hub("H1"), hub("H2")),
    ]
    # The database holds four rebuilds that failed before this one was started, and five once its work is done.
    installation.failed_rebuilds = [4, 5]

    code, written = rebuilt(tmp_path)

    printed = capsys.readouterr()
    assert code == 1
    assert written["rebuild"]["versions_not_rebuilt"] == 1 and "work_done_at" in written["rebuild"]
    assert "The rebuild's work is done" not in printed.out
    assert printed.err.startswith("The run stopped: The rebuild of 1 version failed")
    assert "1 ended failed since the start; the indexing overview showed: none of them" in printed.err
    assert "passages cut before the rebuild" in printed.err


def test_rebuilds_that_failed_before_the_run_started_its_own_are_not_counted_as_the_runs(tmp_path, installation):
    installation.failed_rebuilds = [4, 4]

    code, written = rebuilt(tmp_path)

    assert code == 0
    assert written["rebuild"]["versions_not_rebuilt"] == 0


def test_no_rebuild_is_started_while_the_rebuilds_that_failed_cannot_be_counted(tmp_path, installation, capsys):
    installation.failed_rebuilds = [PsqlFailed("`psql of the test` failed (1): no such container")]

    code, written = rebuilt(tmp_path, "--psql", "psql of the test")

    assert code == 1
    assert installation.psql_commands == ["psql of the test"]
    assert "POST /admin/reindex" not in installation.happened and "rebuild" not in written
    refusal = capsys.readouterr().err
    assert refusal.startswith("The run stopped: ") and "no such container" in refusal


@pytest.mark.parametrize("uncounted", [PsqlFailed("`psql` failed (1): the database is not there"), "no number"])
def test_a_rebuild_whose_failures_cannot_be_counted_once_its_work_is_done_stops_the_run_and_the_file_says_so(
    tmp_path, installation, capsys, uncounted
):
    installation.failed_rebuilds = [0, uncounted]

    code, written = rebuilt(tmp_path)

    assert code == 1
    # When the work was done is kept; for how many versions it failed is not said, and is not taken for none.
    assert "work_done_at" in written["rebuild"] and "versions_not_rebuilt" not in written["rebuild"]
    refusal = capsys.readouterr().err
    assert refusal.startswith("The run stopped: ") and "could not be counted" in refusal


def test_a_reading_of_the_overview_the_wiki_does_not_answer_is_made_again_and_does_not_stop_the_run(
    tmp_path, installation, capsys
):
    # Nothing answers at the wiki's address, twice; then its reverse proxy answers that the API is not there.
    unreached = httpx.ConnectError("All connection attempts failed")
    installation.overviews = [overview(hub("H1", done=0, left=1)), unreached, unreached, 502, overview(hub("H1"))]

    code, written = rebuilt(tmp_path)

    assert code == 0 and "work_done_at" in written["rebuild"]
    # The rebuild was started once, and the overview read again after the same wait as between two readings.
    assert installation.happened.count("POST /admin/reindex") == 1
    assert installation.happened[3:-1] == ["GET /admin/indexing", "waited 30 s"] * 4 + ["GET /admin/indexing"]
    printed = capsys.readouterr().out
    assert printed.count("All connection attempts failed") == 1 and "the wiki answered 502" in printed


def test_a_system_administrator_whose_session_ended_during_the_wait_signs_in_again_and_the_wait_goes_on(
    tmp_path, installation
):
    installation.overviews = [overview(hub("H1", done=0, left=1)), 401, overview(hub("H1"))]

    code, written = rebuilt(tmp_path)

    assert code == 0 and "work_done_at" in written["rebuild"]
    assert (installation.signed_in, installation.happened.count("POST /admin/reindex")) == (2, 1)


@pytest.mark.parametrize("refusals", [[401, 401], [403]])
def test_a_reading_the_wiki_refuses_stops_the_run_and_the_file_says_the_rebuild_that_was_started(
    tmp_path, installation, capsys, refusals
):
    installation.overviews = [overview(hub("H1", done=0, left=1)), *refusals]

    code, written = rebuilt(tmp_path)

    assert code == 1
    # What a run started is not lost with the wait for it.
    assert set(written["rebuild"]) == {"commit", "uncommitted_outside_evaluation", "started_at", "versions"}
    assert written["rebuild"]["versions"] == 3
    refusal = capsys.readouterr().err
    assert refusal.startswith("The run stopped: ") and f"the wiki refused ({refusals[0]})" in refusal


def test_no_rebuild_is_started_while_the_indexing_settings_in_force_are_not_those_the_run_set(
    tmp_path, installation, capsys
):
    # Somebody set the passage overlap back after the run set it.
    installation.indexing["passage_overlap_tokens"] = 50

    code, written = rebuilt(tmp_path)

    assert code == 1
    assert installation.happened == ["GET /admin/indexing-settings"]
    assert "rebuild" not in written
    refusal = capsys.readouterr().err
    assert refusal.startswith("The run stopped: ") and "passage_overlap_tokens: 0 then, 50 now" in refusal


def test_a_start_the_wiki_refuses_for_another_cause_stops_the_run_with_the_wikis_sentence(
    tmp_path, installation, capsys
):
    installation.starts = [(403, {"detail": "Only a system administrator may do this."}, {})]

    code, written = rebuilt(tmp_path)

    assert code == 1
    assert "GET /admin/indexing" not in installation.happened and "rebuild" not in written
    assert "Only a system administrator may do this." in capsys.readouterr().err


def test_a_file_the_settings_command_did_not_write_starts_no_rebuild(tmp_path, installation, capsys):
    code, written = rebuilt(tmp_path, in_force={"limits": {}})

    assert code == 1
    assert installation.happened == [] and written == {"limits": {}}
    assert "is not a file `settings --out` wrote" in capsys.readouterr().err


def test_a_system_administrator_who_cannot_sign_in_starts_no_rebuild(tmp_path, installation, monkeypatch, capsys):
    monkeypatch.setenv("WIKI_EVAL_ADMIN_PASSWORD", "another password")

    code, written = rebuilt(tmp_path)

    assert code == 1
    assert installation.happened == [] and "rebuild" not in written
    assert "Incorrect email or password." in capsys.readouterr().err


# A rebuild an earlier run made, taken over ----------------------------------------------------------------------------

# The rebuild as the run that made it kept it: made at the commit of the checkout unless it says another.
REBUILT = {
    "uncommitted_outside_evaluation": False, "started_at": "2026-12-13T20:00:05Z", "versions": 412,
    "work_done_at": "2026-12-13T20:09:00Z", "versions_not_rebuilt": 0,
}
# What the run that rebuilt kept: it set the passage overlap from 50 to 0, and its check of the expected quotes failed.
KEPT_BY_THE_RUN_THAT_REBUILT = {
    **IN_FORCE,
    "rebuild": REBUILT,
    "expected_quotes_checks": [{"questions": "/questions.toml", "passed": False, "refused": ["Q01: ..."], "noted": []}],
}
# What the settings command wrote for the run that follows: the passage overlap was 0 already.
FOLLOWING = {**IN_FORCE, "in_force_at": "2026-12-13T22:00:00Z", "named_settings_before": {"passage_overlap_tokens": 0}}


def taken_over(tmp_path, earlier: dict) -> tuple[int, dict]:
    """The command run for a run that follows one that rebuilt, given what that run kept (`earlier`): its exit code
    and what the following run's file says afterwards."""
    if "rebuild" in earlier:
        earlier = {**earlier, "rebuild": {"commit": harness.commit(), **earlier["rebuild"]}}
    kept = tmp_path / "in_force_B1_2026-12-13_2000.json"
    kept.write_text(json.dumps(earlier), encoding="utf-8")
    return rebuilt(tmp_path, "--taken-from", str(kept), in_force=FOLLOWING)


def test_a_run_takes_over_the_rebuild_an_earlier_run_made_under_the_same_indexing_settings_and_starts_none(
    tmp_path, installation
):
    code, written = taken_over(tmp_path, KEPT_BY_THE_RUN_THAT_REBUILT)

    assert code == 0
    # Only whether the indexing settings are in force still is read: nothing is started, nothing waited for.
    assert installation.happened == ["GET /admin/indexing-settings"]
    # The rebuild as it was made, with what was changed for it by the run that made it: the overlap from 50 to 0.
    assert written["rebuild"] == {
        "commit": harness.commit(),
        **REBUILT,
        "taken_over_from": {
            "in_force_at": "2026-12-13T20:00:00Z",
            "named_settings": {"passage_overlap_tokens": 0},
            "named_settings_before": {"passage_overlap_tokens": 50},
        },
        "taken_over_at_commit": harness.commit(),
    }
    # The checks of the earlier run are not this run's: it makes its own.
    assert "expected_quotes_checks" not in written
    assert {name: written[name] for name in FOLLOWING} == FOLLOWING


def test_a_rebuild_taken_over_twice_still_says_what_was_changed_for_it_by_the_run_that_made_it(
    tmp_path, installation
):
    made_for = {
        "in_force_at": "2026-12-13T20:00:00Z",
        "named_settings": {"passage_overlap_tokens": 0},
        "named_settings_before": {"passage_overlap_tokens": 50},
    }
    second = {**FOLLOWING, "rebuild": {**REBUILT, "taken_over_from": made_for}}

    code, written = taken_over(tmp_path, second)

    assert code == 0
    assert written["rebuild"]["taken_over_from"] == made_for


def followed(tmp_path, checkout: Path, before: list[tuple[str, bool]], after: list[tuple[str, bool]]):
    """A run that rebuilt on the checkout once the files of `before` were changed there, each committed or not, and
    the run that follows it once those of `after` were, told to take the rebuild over: the following run's exit code,
    what the file of the run that rebuilt says, and what its own says afterwards."""
    for file, committed in before:
        changed(checkout, file, committed=committed)
    code, first = rebuilt(tmp_path)
    assert code == 0
    kept = tmp_path / "in_force_B1_2026-12-13_2000.json"
    kept.write_text(json.dumps(first), encoding="utf-8")
    for file, committed in after:
        changed(checkout, file, committed=committed)
    return *rebuilt(tmp_path, "--taken-from", str(kept), in_force=FOLLOWING), first


@pytest.mark.parametrize(
    ("before", "after"),
    [
        pytest.param([], [(QUESTION_FILE, False)], id="the new cut added to the question file"),
        pytest.param([], [(QUESTION_FILE, True)], id="the new cut added and committed"),
        pytest.param([(QUESTION_FILE, False)], [(QUESTION_FILE, True)], id="a question file committed since"),
    ],
)
def test_a_rebuild_is_taken_over_at_a_commit_that_differs_from_its_own_only_in_the_evaluation_folder(
    tmp_path, installation, checkout, before, after
):
    code, written, first = followed(tmp_path, checkout, before, after)

    # The run repeated after its check failed, the new cut of the same evidence added: no second rebuild.
    assert code == 0
    assert installation.happened.count("POST /admin/reindex") == 1
    # The folder says both commits: the one the passages were cut at, and the one of the run that took them over.
    assert harness.commit() != first["rebuild"]["commit"]
    assert (written["rebuild"]["commit"], written["rebuild"]["taken_over_at_commit"]) == (
        first["rebuild"]["commit"], harness.commit(),
    )
    assert written["rebuild"]["work_done_at"] == first["rebuild"]["work_done_at"]


@pytest.mark.parametrize(
    ("before", "after", "said"),
    [
        pytest.param([], [(OF_THE_WIKI, True)], OF_THE_WIKI, id="the wiki changed by a commit"),
        pytest.param([], [(OF_THE_WIKI, False)], OF_THE_WIKI, id="the wiki changed, not committed"),
        pytest.param([], [("compose.override.yaml", False)], "compose.override.yaml", id="a file no commit holds"),
        pytest.param([(OF_THE_WIKI, False)], [], "that no commit holds", id="rebuilt from files not committed"),
    ],
)
def test_a_rebuild_is_not_taken_over_where_the_checkout_differs_outside_the_evaluation_folder(
    tmp_path, installation, checkout, capsys, before, after, said
):
    code, written, _ = followed(tmp_path, checkout, before, after)

    assert code == 1
    assert "rebuild" not in written and installation.happened.count("POST /admin/reindex") == 1
    refusal = capsys.readouterr().err
    assert refusal.startswith("The run stopped: ") and "outside the evaluation folder" in refusal and said in refusal
    assert refusal.rstrip().endswith("Start a rebuild for this run")


@pytest.mark.parametrize(
    ("earlier", "said"),
    [
        (IN_FORCE, "says of no rebuild"),
        ({**IN_FORCE, "rebuild": {"started_at": "2026-12-13T20:00:05Z", "versions": 412}},
         "its work was not waited for to its end"),
        ({**IN_FORCE, "rebuild": {**REBUILT, "versions_not_rebuilt": 2}}, "the rebuild of 2 versions failed"),
        ({**IN_FORCE, "rebuild": {name: said for name, said in REBUILT.items() if name != "versions_not_rebuilt"}},
         "the versions whose rebuild failed could not be counted"),
        ({**IN_FORCE, "rebuild": {**REBUILT, "commit": "fffffff"}},
         "commit fffffff, which this checkout does not know"),
        ({**KEPT_BY_THE_RUN_THAT_REBUILT,
          "wiki_wide_settings": {"indexing": {**INDEXING, "passage_overlap_tokens": 50}, "assistant": {}}},
         "passage_overlap_tokens: 50 then, 0 now"),
        ({"limits": {}}, "is not a file a run with a rebuild kept"),
    ],
)
def test_a_rebuild_not_done_failed_not_counted_or_made_at_an_unknown_commit_or_under_other_settings_is_not_taken_over(
    tmp_path, installation, capsys, earlier, said
):
    code, written = taken_over(tmp_path, earlier)

    assert code == 1
    assert "rebuild" not in written and "POST /admin/reindex" not in installation.happened
    refusal = capsys.readouterr().err
    assert refusal.startswith("The run stopped: ") and said in refusal
