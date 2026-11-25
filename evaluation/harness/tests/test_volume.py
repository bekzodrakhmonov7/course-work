"""The generator of the test volume (decision A3) on a small size: repeatable with a seed, the sizes it is asked for,
a passage per section, and no value of the fixture."""

import re
import tomllib
from pathlib import Path

import pytest

from evaluation.harness.fixture import check_layer
from evaluation.harness.generated_text import FIRST_NAMES, LAST_NAMES, VOCABULARY, words
from evaluation.harness.plan import plan
from evaluation.harness.volume import Sizes, generate

SMALL = Sizes(accounts=7, hubs=2, pages=6, attachments=3, sections=(3, 5))


@pytest.fixture
def wiki_settings(monkeypatch):
    """Enough settings for the wiki's own modules to be imported; the harness itself needs none."""
    monkeypatch.setenv("WIKI_JWT_SECRET_KEY", "a" * 64)
    from course_work.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def files(volume):
    return {
        (item.id, version.number): version.file.read_bytes()
        for item in volume.fixture.items
        for version in item.versions
    }


def test_the_same_seed_makes_the_same_volume(tmp_path):
    first = generate(7, SMALL, tmp_path / "a", admin_email="root@x.test")
    second = generate(7, SMALL, tmp_path / "b", admin_email="root@x.test")
    assert first.fixture.hubs == second.fixture.hubs
    assert first.fixture.accounts == second.fixture.accounts
    assert [(i.id, i.title, i.file_name, i.page) for i in first.fixture.items] == [
        (i.id, i.title, i.file_name, i.page) for i in second.fixture.items
    ]
    assert files(first) == files(second)


def test_another_seed_makes_another_volume(tmp_path):
    first = generate(7, SMALL, tmp_path / "a", admin_email="root@x.test")
    other = generate(8, SMALL, tmp_path / "b", admin_email="root@x.test")
    assert files(first) != files(other)


def test_the_volume_holds_the_sizes_it_is_asked_for_and_the_loader_can_plan_it(tmp_path):
    volume = generate(1, SMALL, tmp_path, admin_email="root@x.test")
    fixture = volume.fixture
    check_layer(fixture, fixture.items)
    steps = plan(fixture)

    assert len(fixture.hubs) == 2
    # The first system administrator, who exists already and invites the others, counts among the accounts.
    assert len(fixture.accounts) == 7
    assert fixture.first_system_administrator.email == "root@x.test"
    generated = [a for a in fixture.accounts if a.global_role == "user"]
    assert len(generated) == 6
    assert all(a.memberships for a in generated)
    # The wiki refuses the reserved domain .test; it accepts .example.
    assert all(a.email.endswith("@volume.example") for a in generated)
    assert len([i for i in fixture.items if i.kind == "page"]) == 6
    assert len([i for i in fixture.items if i.kind == "attachment"]) == 3
    assert [s.act for s in steps].count("invite") == 6
    for hub in fixture.hubs:
        titles = [i.title or i.file_name for i in fixture.items if i.hub == hub.id]
        assert len(titles) == len(set(titles))
    for item in fixture.items:
        if item.kind == "attachment":
            assert fixture.item(item.page).hub == item.hub


def test_the_volume_counts_one_passage_per_section_within_the_range_asked_for(tmp_path):
    volume = generate(1, SMALL, tmp_path, admin_email="root@x.test")
    headings = sum(
        item.versions[0].file.read_text(encoding="utf-8").count("<h2>" if item.kind == "page" else "\n## ")
        for item in volume.fixture.items
    )
    assert volume.sections == headings
    assert 9 * 3 <= volume.sections <= 9 * 5


def test_the_wiki_cuts_each_generated_document_into_one_passage_per_section(tmp_path, wiki_settings):
    from course_work.services.search_index import DoclingExtractor

    extractor = DoclingExtractor()
    volume = generate(2, Sizes(accounts=2, hubs=1, pages=2, attachments=2, sections=(4, 8)), tmp_path,
                      admin_email="root@x.test")
    passages = 0
    for item in volume.fixture.items:
        content = item.versions[0].file.read_text(encoding="utf-8")
        if item.kind == "page":
            passages += len(extractor.html(content))
        else:
            passages += len(extractor.file(content.encode(), "text/markdown", item.file_name))
    assert passages == volume.sections


def test_a_generated_page_keeps_to_the_editors_content_schema(tmp_path, wiki_settings):
    from course_work.services.pages._content import sanitize_html

    volume = generate(3, SMALL, tmp_path, admin_email="root@x.test")
    for item in volume.fixture.items:
        if item.kind == "page":
            content = item.versions[0].file.read_text(encoding="utf-8")
            assert sanitize_html(content) == content


ROOT = Path(__file__).resolve().parents[3]


def fixture_values() -> list[str]:
    """What the fixture names: its organisation, hubs, accounts and the check texts and values of its markers."""
    raw = tomllib.loads((ROOT / "evaluation" / "fixture" / "fixture.toml").read_text(encoding="utf-8"))
    values = [raw["organisation"]["name"]]
    values += [hub["name"] for hub in raw["hubs"]]
    values += [account["display_name"] for account in raw["accounts"]]
    for marker in raw["markers"]:
        values += [*marker["check_text"], marker["value"]]
    return values


def formable(phrase: str) -> bool:
    """Whether generated text could hold `phrase`: it holds no digit and only words of the vocabulary."""
    return not re.search(r"\d", phrase) and all(w in VOCABULARY for w in words(phrase))


def development_set_names() -> set[str]:
    """Names in the development set (`measurement/`): capitalised words in the middle of a sentence."""
    names = set()
    for path in (ROOT / "measurement").rglob("*"):
        if path.suffix in (".html", ".toml", ".md", ".txt", ".json"):
            text = re.sub(r"<[^>]+>", " ", path.read_text(encoding="utf-8", errors="replace"))
            names |= {w.lower() for w in re.findall(r"(?<=[a-z,] )[A-Z][a-z]+", text)}
    return names


def test_generated_text_cannot_hold_a_value_of_the_fixture():
    assert [value for value in fixture_values() if formable(value)] == []


def test_generated_text_holds_no_digit_and_no_name_of_the_development_set(tmp_path):
    names = development_set_names()
    assert names, "the development set was not found"
    assert sorted(VOCABULARY & names) == []
    assert sorted({n.lower() for n in FIRST_NAMES + LAST_NAMES} & names) == []
    volume = generate(4, SMALL, tmp_path, admin_email="root@x.test")
    for item in volume.fixture.items:
        content = re.sub(r"<[^>]+>", " ", item.versions[0].file.read_text(encoding="utf-8"))
        assert not re.search(r"\d", content)
        for value in fixture_values():
            assert value.lower() not in content.lower()
