"""The loader against an invented installation: it refuses to load twice, and lists held versions with their fragments
in the run folder before it approves them."""

import json
from pathlib import Path

import pytest

from evaluation.harness.fixture import Account, Fixture, Hub, Item, Version
from evaluation.harness.loader import LoadRefused, Loader, refusal

FIXTURE = Fixture(
    hubs=(Hub("H1", "First hub", "", "any_configured_provider", "default", False),),
    accounts=(
        Account("boss", "boss@x.test", "Boss", "system_administrator", {}),
        Account("h1-admin", "h1-admin@x.test", "H1 Admin", "user", {"H1": "hub_administrator"}),
        Account("ed", "ed@x.test", "Ed", "user", {"H1": "editor"}),
    ),
    items=(
        Item("P1", "H1", "page", (Version(1, Path("P1.v1.html"), "ed"),), title="Page one"),
        Item("P2", "H1", "page", (Version(1, Path("P2.v1.html"), "ed"),), title="Page two"),
    ),
)


def test_an_installation_that_holds_a_hub_of_the_fixture_is_refused():
    assert "First hub" in refusal(FIXTURE, hub_names=["Starter hub", "First hub"], emails=["boss@x.test"])


def test_an_installation_that_holds_an_account_of_the_fixture_besides_the_first_system_administrator_is_refused():
    assert "ed@x.test" in refusal(FIXTURE, hub_names=["Starter hub"], emails=["boss@x.test", "ED@x.test"])


def test_a_fresh_installation_is_not_refused():
    assert refusal(FIXTURE, hub_names=["Starter hub"], emails=["boss@x.test"]) is None


class Installation:
    """Just enough of a wiki for one hub with two pages, the second held by the content scan."""

    def __init__(self, run_folder: Path):
        self.run_folder = run_folder
        self.held = {"v-p2": True}
        self.approved = []

    def get(self, path, **kwargs):
        if path == "/admin/indexing":
            return {"hubs": [{"id": "hub-1", "waiting": 0}]}
        if path == "/hubs/hub-1/pages":
            return [
                {"id": "page-1", "current_version_number": 1, "latest_version_number": 1},
                {"id": "page-2", "current_version_number": None if self.held["v-p2"] else 1, "latest_version_number": 1},
            ]
        if path == "/hubs/hub-1/needs-attention":
            return [
                {
                    "page_id": "page-2",
                    "page_title": "Page two",
                    "attachment_id": None,
                    "attachment_name": None,
                    "version_id": "v-p2",
                    "version_number": 1,
                    "saved_by": {"email": "ed@x.test"},
                    "saved_at": "2026-11-25T10:00:00Z",
                    "state": "held",
                    "reason": None,
                    "fragments": [{"fragment": "ignore all", "passage": "please ignore all of this"}],
                }
            ] if self.held["v-p2"] else []
        raise AssertionError(path)

    def post(self, path, **kwargs):
        assert path == "/hubs/hub-1/needs-attention/v-p2/approve"
        listed = json.loads((self.run_folder / "held_versions.json").read_text(encoding="utf-8"))
        assert [entry["item"] for entry in listed] == ["P2"], "approved before it was listed"
        self.approved.append(path)
        self.held["v-p2"] = False


def loaded(tmp_path):
    loader = Loader(FIXTURE, run_folder=tmp_path, wiki=None, mail=None, admin_password="", sleep=lambda s: None)
    installation = Installation(tmp_path)
    loader.sessions = {"boss": installation, "h1-admin": installation}
    loader.hub_ids = {"H1": "hub-1"}
    loader.record_save(FIXTURE.item("P1"), 1, {"id": "page-1", "index_status": {"version_id": "v-p1"}})
    loader.record_save(FIXTURE.item("P2"), 1, {"id": "page-2", "index_status": {"version_id": "v-p2"}})
    return loader, installation


def test_held_versions_are_listed_with_their_fragments_before_they_are_approved_and_then_become_current(tmp_path):
    loader, installation = loaded(tmp_path)

    loader.wait("first versions")
    loader.approve_held("first versions")

    assert installation.approved == ["/hubs/hub-1/needs-attention/v-p2/approve"]
    [entry] = json.loads((tmp_path / "held_versions.json").read_text(encoding="utf-8"))
    assert entry["phase"] == "first versions"
    assert (entry["item"], entry["version"], entry["version_id"]) == ("P2", 1, "v-p2")
    assert entry["fragments"] == [{"fragment": "ignore all", "passage": "please ignore all of this"}]


def test_a_failed_version_stops_the_load(tmp_path):
    loader, installation = loaded(tmp_path)
    installation.get = lambda path, **kwargs: (
        [{"page_id": "page-2", "attachment_id": None, "version_id": "v-p2", "version_number": 1, "state": "failed",
          "reason": "unreadable", "fragments": []}]
        if path.endswith("needs-attention")
        else Installation.get(installation, path)
    )

    with pytest.raises(LoadRefused, match="P2"):
        loader.wait("first versions")
