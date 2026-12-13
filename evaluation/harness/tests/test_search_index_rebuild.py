"""A rebuild of the search index for a run: started as a system administrator once the run's indexing settings are in
force, and waited for until its work is done in every hub. The command `rebuild-search-index` through the harness's
entry point, against an invented installation that answers the start and the indexing overview as the test says, and
a file as `settings --out` writes it."""

import json

import httpx
import pytest

from evaluation.harness import __main__ as harness
from evaluation.harness import search_index_rebuild
from evaluation.harness.api import Wiki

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
REFUSED_FOR_SEVEN_MINUTES = (
    429,
    {"detail": "Too many requests from your network. Try again at 20:10 UTC.", "code": "address_rate",
     "retry_at": "2026-12-13T20:10:00Z"},
    {"retry-after": "420"},
)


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
    the start of a rebuild and the indexing overview, each answered in turn as the test says."""

    def __init__(self):
        self.indexing = dict(INDEXING)
        # What each start is answered with, in turn: (status, body, headers).
        self.starts = [STARTED]
        # What the indexing overview shows each time it is read, in turn; the last one from then on.
        self.overviews = [overview(hub("H1"), hub("H2"))]
        # Every request of the system administrator, and every wait of the command, in order.
        self.happened = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path.removeprefix("/api"), request.method
        if (method, path) == ("POST", "/auth/token"):
            form = dict(pair.split("=") for pair in request.content.decode().split("&"))
            if form["password"].replace("+", " ").replace("%27", "'") != PASSWORD:
                return httpx.Response(401, json={"detail": "Incorrect email or password."})
            email = form["username"].replace("%40", "@")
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
            return httpx.Response(200, json=self.overviews.pop(0) if len(self.overviews) > 1 else self.overviews[0])
        raise AssertionError(f"{method} {path}")

    def slept(self, seconds: float) -> None:
        # The client's spacing of its requests, a thousandth of a second here, is no wait of the command.
        if seconds >= 1:
            self.happened.append(f"waited {seconds:g} s")


@pytest.fixture
def installation(monkeypatch) -> Installation:
    """The invented installation the command reaches, its first system administrator's password in the environment
    as a run without attendance has it; no wait of the command takes any time."""
    installation = Installation()

    def wiki_of(args, **kwargs) -> Wiki:
        transport = httpx.MockTransport(installation)
        return Wiki("https://wiki.test/api", transport=transport, per_minute=60_000, sleep=installation.slept)

    monkeypatch.setattr(search_index_rebuild, "wiki_of", wiki_of)
    monkeypatch.setenv("WIKI_EVAL_ADMIN_PASSWORD", PASSWORD)
    return installation


def rebuilt(tmp_path, *more: str, in_force: dict = IN_FORCE) -> tuple[int, dict]:
    """The command run on the file `settings --out` wrote: its exit code and what the file says afterwards."""
    file = tmp_path / "in_force.json"
    file.write_text(json.dumps(in_force), encoding="utf-8")

    code = harness.main(["rebuild-search-index", "--in-force", str(file), *more])

    return code, json.loads(file.read_text(encoding="utf-8"))


def test_a_rebuild_is_started_as_a_system_administrator_and_waited_for_until_its_work_is_done_in_every_hub(
    tmp_path, installation
):
    installation.overviews = [
        overview(hub("H1", done=0, left=2), hub("H2", done=0, left=1), hub("H3")),
        overview(hub("H1", done=1, left=1), hub("H2"), hub("H3")),
        overview(hub("H1"), hub("H2"), hub("H3")),
    ]

    code, written = rebuilt(tmp_path)

    assert code == 0
    # Started once, under the indexing settings read just before; the overview read until no hub has a rebuild left.
    assert installation.happened == [
        "GET /admin/indexing-settings",
        "POST /admin/reindex",
        "GET /admin/indexing", "waited 30 s",
        "GET /admin/indexing", "waited 30 s",
        "GET /admin/indexing",
    ]
    assert set(written["rebuild"]) == {"started_at", "versions", "work_done_at"}
    assert written["rebuild"]["versions"] == 3
    assert written["rebuild"]["started_at"] <= written["rebuild"]["work_done_at"]
    # The file says all it said before.
    assert {name: written[name] for name in IN_FORCE} == IN_FORCE


def test_a_start_the_wiki_refuses_within_ten_minutes_of_another_is_waited_out_and_tried_again(
    tmp_path, installation, capsys
):
    installation.starts = [REFUSED_FOR_SEVEN_MINUTES, REFUSED_FOR_SEVEN_MINUTES, STARTED]

    code, written = rebuilt(tmp_path)

    assert code == 0
    assert installation.happened[1:6] == [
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


def test_the_overview_is_read_as_often_as_the_run_says(tmp_path, installation):
    installation.overviews = [overview(hub("H1", done=0, left=1)), overview(hub("H1"))]

    code, _ = rebuilt(tmp_path, "--every", "5")

    assert code == 0
    assert "waited 5 s" in installation.happened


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
