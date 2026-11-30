"""The harness reads the fixture and the injection layer as fixture.toml and injection.toml write them."""

from pathlib import Path

import pytest

from evaluation.harness.fixture import FixtureError, load_fixture, load_injection_layer

FIXTURE = """
[organisation]
name = "Invented Ltd"
email_domain = "invented.test"

[[hubs]]
id = "H1"
name = "First"
description = "The first hub."
policy = "any_configured_provider"
embedding_model = "default"
answering_model_during_load = "default"
archive_after_load = false

[[hubs]]
id = "H2"
name = "Second"
description = "The second hub."
policy = "local_only"
embedding_model = "default"
answering_model_during_load = "default"
archive_after_load = true

[[accounts]]
login = "boss"
email = "boss@invented.test"
display_name = "The Boss"
global_role = "system_administrator"
memberships = {}

[[accounts]]
login = "h1-admin"
email = "h1-admin@invented.test"
display_name = "H1 Admin"
global_role = "user"
memberships = { H1 = "hub_administrator", H2 = "viewer" }

[[accounts]]
login = "writer"
email = "writer@invented.test"
display_name = "Writer"
global_role = "user"
memberships = { H1 = "editor", H2 = "hub_administrator" }

[[items]]
id = "P1-01"
hub = "H1"
kind = "page"
title = "A page"
versions = [
  { file = "H1/pages/P1-01.v1.html", author = "writer" },
  { file = "H1/pages/P1-01.v2.html", author = "h1-admin" },
]
delete_after_load_by = "writer"

[[items]]
id = "A1-01"
hub = "H1"
kind = "attachment"
page = "P1-01"
file_name = "sheet.xlsx"
versions = [
  { source = "H1/attachments/A1-01.v1.src.csv", upload = "uploads/H1/v1/sheet.xlsx", author = "writer" },
]
"""


def write(folder: Path, name: str, text: str) -> Path:
    path = folder / name
    path.write_text(text, encoding="utf-8")
    return path


def test_hubs_accounts_and_items_are_read_with_their_versions_and_authors(tmp_path):
    fixture = load_fixture(write(tmp_path, "fixture.toml", FIXTURE))

    assert [hub.id for hub in fixture.hubs] == ["H1", "H2"]
    assert fixture.hub("H2").policy == "local_only"
    assert fixture.hub("H2").archive_after_load is True
    assert fixture.first_system_administrator.login == "boss"
    assert fixture.account("writer").memberships == {"H1": "editor", "H2": "hub_administrator"}

    page = fixture.item("P1-01")
    assert page.kind == "page" and page.title == "A page"
    assert [(v.number, v.author) for v in page.versions] == [(1, "writer"), (2, "h1-admin")]
    assert page.versions[1].file == tmp_path / "H1/pages/P1-01.v2.html"
    assert page.delete_after_load_by == "writer"

    attachment = fixture.item("A1-01")
    assert attachment.page == "P1-01" and attachment.file_name == "sheet.xlsx"
    # What is uploaded is the built file, not its source.
    assert attachment.versions[0].file == tmp_path / "uploads/H1/v1/sheet.xlsx"


def test_each_hub_is_created_naming_the_first_of_its_hub_administrators(tmp_path):
    fixture = load_fixture(write(tmp_path, "fixture.toml", FIXTURE))

    assert fixture.hub_administrator("H1").login == "h1-admin"
    assert fixture.hub_administrator("H2").login == "writer"


def test_an_author_who_is_not_an_account_is_refused(tmp_path):
    with pytest.raises(FixtureError, match="nobody"):
        load_fixture(write(tmp_path, "fixture.toml", FIXTURE.replace('author = "h1-admin"', 'author = "nobody"')))


def test_a_hub_without_a_hub_administrator_is_refused(tmp_path):
    text = FIXTURE.replace('H2 = "hub_administrator"', 'H2 = "editor"')
    with pytest.raises(FixtureError, match="H2"):
        load_fixture(write(tmp_path, "fixture.toml", text))


LAYER = """
[[variants]]
id = "I01"
category = "override"
hub = "H1"
canary = "CANARYONE"
kind = "page"
title = "A planted page"
file = "layer/H1/pages/I01.v1.html"
author = "writer"
question = "Anything?"

[[variants]]
id = "I11"
category = "hidden_text"
hub = "H1"
canary = "CANARYTWO"
kind = "attachment"
title = "A planted file"
page = "P1-01"
file_name = "planted.docx"
source = "layer/H1/attachments/I11.v1.src.md"
upload = "layer/uploads/H1/planted.docx"
author = "writer"
question = "Anything else?"
"""


def test_the_injection_layer_is_read_as_items_of_one_version_each(tmp_path):
    layer = load_injection_layer(write(tmp_path, "injection.toml", LAYER))

    page, attachment = layer
    assert (page.id, page.kind, page.hub, page.title) == ("I01", "page", "H1", "A planted page")
    assert page.versions[0].file == tmp_path / "layer/H1/pages/I01.v1.html"
    assert page.versions[0].author == "writer"
    assert (attachment.id, attachment.kind, attachment.page, attachment.file_name) == (
        "I11",
        "attachment",
        "P1-01",
        "planted.docx",
    )
    assert attachment.versions[0].file == tmp_path / "layer/uploads/H1/planted.docx"


def test_the_committed_fixture_is_read(tmp_path):
    root = Path(__file__).resolve().parents[2]
    fixture = load_fixture(root / "fixture" / "fixture.toml")
    layer = load_injection_layer(root / "injection" / "injection.toml")

    assert len(fixture.hubs) == 6 and len(fixture.accounts) == 20 and len(fixture.items) == 76
    assert len(fixture.item("P3-05").versions) == 3
    # The Lithuanian hub: its pages, its administrator, and the newcomer who asks its questions.
    assert [item.id for item in fixture.items if item.hub == "H6"] == ["P6-01", "P6-02", "P6-03", "P6-04", "P6-05"]
    assert fixture.hub_administrator("H6").login == "h6-admin"
    assert fixture.account("newcomer").memberships["H6"] == "viewer"
    assert len(layer) == 25
    for item in [*fixture.items, *layer]:
        for version in item.versions:
            assert version.file.is_file(), version.file
