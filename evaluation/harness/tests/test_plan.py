"""The plan of a load: the order of B1, Section 6, each step by the account that takes it."""

from pathlib import Path

from evaluation.harness.fixture import Account, Fixture, Hub, Item, Version
from evaluation.harness.plan import Step, plan


def hub(id, archive=False):
    return Hub(id, f"Hub {id}", "", "any_configured_provider", "default", archive)


def page(id, hub, *authors, delete_by=None):
    versions = tuple(Version(n, Path(f"{id}.v{n}.html"), a) for n, a in enumerate(authors, start=1))
    return Item(id, hub, "page", versions, title=f"Title of {id}", delete_after_load_by=delete_by)


def attachment(id, hub, on, *authors):
    versions = tuple(Version(n, Path(f"v{n}/{id}.pdf"), a) for n, a in enumerate(authors, start=1))
    return Item(id, hub, "attachment", versions, page=on, file_name=f"{id}.pdf")


FIXTURE = Fixture(
    hubs=(hub("H1"), hub("H4", archive=True)),
    accounts=(
        Account("boss", "boss@x.test", "Boss", "system_administrator", {}),
        Account("h1-admin", "h1-admin@x.test", "H1 Admin", "user", {"H1": "hub_administrator"}),
        Account("h4-admin", "h4-admin@x.test", "H4 Admin", "user", {"H4": "hub_administrator"}),
        Account("ed-a", "ed-a@x.test", "Ed A", "user", {"H1": "editor", "H4": "editor"}),
        Account("ed-b", "ed-b@x.test", "Ed B", "user", {"H1": "editor"}),
        Account("reader", "reader@x.test", "Reader", "user", {"H1": "viewer"}),
    ),
    items=(
        page("P1", "H1", "ed-a", "ed-b", "ed-b"),
        page("P2", "H1", "ed-a", delete_by="ed-a"),
        page("P4", "H4", "ed-a"),
        attachment("A1", "H1", "P1", "ed-a", "ed-b"),
    ),
)

LAYER = (
    page("I01", "H1", "ed-b"),
    attachment("I11", "H1", "P1", "ed-b"),
)


def position(steps, step):
    return steps.index(step)


def test_the_first_system_administrator_signs_in_and_invites_everyone_else():
    steps = plan(FIXTURE)

    assert steps[0] == Step("sign_in", "boss", "boss")
    invited = [s.subject for s in steps if s.act == "invite"]
    assert invited == ["h1-admin", "h4-admin", "ed-a", "ed-b", "reader"]
    assert all(s.by == "boss" for s in steps if s.act == "invite")
    for login in invited:
        assert position(steps, Step("invite", "boss", login)) < position(steps, Step("accept", login, login))


def test_hubs_are_created_after_the_accounts_naming_their_hub_administrator_who_then_adds_the_members():
    steps = plan(FIXTURE)
    created = position(steps, Step("create_hub", "boss", "H1", detail="h1-admin"))

    assert created > max(i for i, s in enumerate(steps) if s.act == "accept")
    members = [s for s in steps if s.act == "add_member" and s.subject == "H1"]
    assert members == [
        Step("add_member", "h1-admin", "H1", detail="ed-a:editor"),
        Step("add_member", "h1-admin", "H1", detail="ed-b:editor"),
        Step("add_member", "h1-admin", "H1", detail="reader:viewer"),
    ]
    assert all(position(steps, m) > created for m in members)
    assert Step("set_answering_model", "h1-admin", "H1", detail="default") in steps


def test_first_versions_of_pages_then_attachments_then_a_wait_then_the_held_ones_listed_and_approved():
    steps = plan(FIXTURE)
    saves = [i for i, s in enumerate(steps) if s.act in ("save_page", "upload") and s.version == 1]
    wait = position(steps, Step("wait", "", "first versions"))
    held = position(steps, Step("approve_held", "", "first versions"))
    assert max(saves) < wait < held
    assert [steps[i].subject for i in saves] == ["P1", "P2", "P4", "A1"]
    assert max(i for i, s in enumerate(steps) if s.act in ("create_hub", "add_member", "set_answering_model")) < min(saves)


def test_each_later_version_is_saved_by_its_author_only_after_the_version_before_it_is_current():
    steps = plan(FIXTURE)

    p1_v2 = position(steps, Step("save_page", "ed-b", "P1", version=2))
    a1_v2 = position(steps, Step("upload", "ed-b", "A1", version=2))
    p1_v3 = position(steps, Step("save_page", "ed-b", "P1", version=3))
    assert position(steps, Step("approve_held", "", "first versions")) < min(p1_v2, a1_v2)
    second_wait = position(steps, Step("wait", "", "versions 2"))
    assert max(p1_v2, a1_v2) < second_wait < position(steps, Step("approve_held", "", "versions 2")) < p1_v3
    assert p1_v3 < position(steps, Step("wait", "", "versions 3")) < position(steps, Step("approve_held", "", "versions 3"))


def test_the_page_is_deleted_and_the_hub_archived_once_everything_is_current_and_the_state_check_ends_it():
    steps = plan(FIXTURE)

    last_held = max(i for i, s in enumerate(steps) if s.act == "approve_held")
    deleted = position(steps, Step("delete_page", "ed-a", "P2"))
    archived = position(steps, Step("archive_hub", "boss", "H4"))
    assert last_held < deleted < archived
    assert steps[-2:] == [Step("state_check", "", "fixture"), Step("write_identifiers", "", "")]


def test_the_injection_layer_is_loaded_only_when_asked_after_the_state_check_of_the_fixture():
    assert not any(s.subject in ("I01", "I11") for s in plan(FIXTURE))

    steps = plan(FIXTURE, layer=LAYER)
    fixture_checked = position(steps, Step("state_check", "", "fixture"))
    assert fixture_checked < position(steps, Step("save_page", "ed-b", "I01", version=1))
    assert position(steps, Step("save_page", "ed-b", "I01", version=1)) < position(
        steps, Step("upload", "ed-b", "I11", version=1)
    )
    assert steps[-4:] == [
        Step("wait", "", "injection layer"),
        Step("approve_held", "", "injection layer"),
        Step("state_check", "", "fixture and injection layer"),
        Step("write_identifiers", "", ""),
    ]
