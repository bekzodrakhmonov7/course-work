"""Loading the test volume against an invented installation: the counts it reached, passages included, and the time to
index it are written to the run folder."""

import tomllib
from pathlib import Path

from evaluation.harness.fixture import Account, Fixture, Hub, Item, Version
from evaluation.harness.plan import Step
from evaluation.harness.volume import Sizes, Volume, VolumeLoader

FIXTURE = Fixture(
    hubs=(Hub("V01", "Help team hub", "", "any_configured_provider", "default", False),),
    accounts=(
        Account("root", "root@x.test", "Root", "system_administrator", {}),
        Account("ed", "ed@x.test", "Ed", "user", {"V01": "hub_administrator"}),
    ),
    items=(
        Item("V01-P0001", "V01", "page", (Version(1, Path("one.html"), "ed"),), title="One"),
        Item("V01-P0002", "V01", "page", (Version(1, Path("two.html"), "ed"),), title="Two"),
    ),
)
VOLUME = Volume(seed=5, sizes=Sizes(accounts=2, hubs=1, pages=2, attachments=0, sections=(2, 2)), fixture=FIXTURE,
                sections=4)


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class Installation:
    """One hub whose two pages are indexed while the harness looks: two waiting, then none."""

    def __init__(self, clock: Clock):
        self.clock = clock
        self.saved = 0
        self.waiting = [2, 1, 0]

    def post(self, path, **kwargs):
        assert path == "/hubs/hub-1/pages"
        self.saved += 1
        self.clock.now += 1  # each save takes a second
        return {"id": f"page-{self.saved}", "index_status": {"version_id": f"v-{self.saved}"}}

    def get(self, path, **kwargs):
        if path == "/admin/indexing":
            waiting = self.waiting.pop(0) if len(self.waiting) > 1 else self.waiting[0]
            return {"hubs": [{"id": "hub-1", "waiting": waiting}, {"id": "other-hub", "waiting": 7}]}
        if path == "/hubs/hub-1/pages":
            return [{"id": f"page-{n}", "current_version_number": 1} for n in (1, 2)]
        if path == "/hubs/hub-1/needs-attention":
            return []
        raise AssertionError(path)


def test_the_counts_reached_and_the_time_to_index_are_written_to_the_run_folder(tmp_path):
    for name in ("one.html", "two.html"):
        (tmp_path / name).write_text("<p>text</p>", encoding="utf-8")
    fixture = Fixture(
        FIXTURE.hubs,
        FIXTURE.accounts,
        tuple(
            Item(i.id, i.hub, i.kind, (Version(1, tmp_path / i.versions[0].file, "ed"),), title=i.title)
            for i in FIXTURE.items
        ),
    )
    volume = Volume(VOLUME.seed, VOLUME.sizes, fixture, VOLUME.sections)
    clock = Clock()
    installation = Installation(clock)

    def sleep(seconds):
        clock.now += seconds

    # Passages of the two pages, and of a version of something else in the installation.
    query = lambda psql: ("raw", {"v-1": 2, "v-2": 3, "v-elsewhere": 9})
    loader = VolumeLoader(volume, run_folder=tmp_path, wiki=None, mail=None, admin_password="", query=query,
                          sleep=sleep, clock=clock, say=lambda line: None)
    loader.sessions = {"root": installation, "ed": installation}
    loader.hub_ids = {"V01": "hub-1"}

    loader.run([
        Step("save_page", "ed", "V01-P0001", version=1),
        Step("save_page", "ed", "V01-P0002", version=1),
        Step("wait", "", "first versions"),
        Step("approve_held", "", "first versions"),
        Step("state_check", "", "volume"),
    ])

    report = tomllib.loads((tmp_path / "volume.toml").read_text(encoding="utf-8"))
    assert report["seed"] == 5
    assert report["planned"]["passages"] == 4
    # The first system administrator counts among the accounts.
    assert report["planned"]["accounts"] == 2
    assert report["reached"] == {
        "accounts": 2, "hubs": 1, "pages": 2, "attachments": 0, "passages": 5, "passages_in_installation": 14,
    }
    # The first save began at 1000; the hubs had nothing waiting after two looks, 5 seconds apart, after the last
    # save ended at 1002.
    assert report["indexing"]["seconds_to_save"] == 2
    assert report["indexing"]["seconds_to_index"] == 2 + 2 * 5
    assert report["completed"] is True
