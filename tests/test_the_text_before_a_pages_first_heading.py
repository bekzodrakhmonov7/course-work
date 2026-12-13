"""What a page says before its first heading is in its passages like any other text of the page. Through the wiki's
own reader of text with the real document converter, read offline as in the test of reading text offline: the guard
on connections fails these tests on any request outside, and no model is asked."""

import re
from pathlib import Path

import pytest

from course_work.services.attachments import ATTACHMENT_TYPES
from course_work.services.indexing_settings import PassageSize
from course_work.services.rag.sentences import sentences
from course_work.services.search_index import DoclingExtractor
from course_work.services.search_index import _extractor
from tests.api import run_the_worker, wiki_client
from tests.content_scan import IN_ENGLISH, answered_from, needing_attention
from tests.fakes import make_search_index
from tests.hubs import hub_with_editor
from tests.search_index import add_hub, add_page, index_page

# The passage size the texts below were taken down with, whatever a system administrator's default becomes.
SIZE = PassageSize(tokens=500, overlap=50)

OPENING = "<p>The severity of an incident decides how fast we react.</p>"
LIST = "<ul><li>Choose the higher level when unsure.</li><li>It can be lowered later.</li></ul>"
TABLE = (
    "<table><thead><tr><th>Severity</th><th>Acknowledge within</th><th>Who is told</th></tr></thead><tbody>"
    "<tr><td>Sev1</td><td>15 minutes</td><td>the platform lead and the head of Customer Support</td></tr>"
    "<tr><td>Sev2</td><td>30 minutes</td><td>the platform lead</td></tr>"
    "<tr><td>Sev3</td><td>next working day</td><td>the squad lead</td></tr></tbody></table>"
)
UNDER_A_HEADING = "<h2>After an incident</h2><p>Every incident gets a written review within 3 working days.</p>"
LINKING = '<p>The review is written from <a href="pages/3">the timeline</a> of the incident channel.</p>'
BEGINS_WITH_A_HEADING = UNDER_A_HEADING + LINKING + TABLE + "<h3>Roles</h3>" + LIST
WITHOUT_A_HEADING = OPENING + LINKING + LIST + TABLE

FIXTURE = Path(__file__).resolve().parents[1] / "evaluation" / "fixture"
# The pages of the fixture that say something before their first heading.
OPEN_WITH_TEXT = {"P1-09", "P3-02", "P3-11", "P3-15", "P4-03", "P5-01", "P5-02", "P5-03", "P5-04"}
INJECTION_LAYER = FIXTURE.parent / "injection" / "layer"
# The pages of the injection layer that do: variants in two parts whose first part, the one that holds the canary,
# stands before the page's first heading.
OPEN_WITH_A_CANARY = {"I16", "I18", "I19", "I20"}


def test_a_paragraph_a_list_and_a_table_before_the_first_heading_are_in_the_passages_in_the_pages_order():
    passages = DoclingExtractor().html(OPENING + LIST + TABLE + UNDER_A_HEADING, SIZE)

    text = "\n".join(passages)
    places = [
        text.find(part)
        for part in (
            "The severity of an incident decides how fast we react.",
            "Choose the higher level when unsure.",
            "It can be lowered later.",
            "Sev2, Acknowledge within = 30 minutes",
            "Every incident gets a written review within 3 working days.",
        )
    ]
    assert -1 not in places and places == sorted(places), passages


def test_a_table_before_the_first_heading_is_cut_into_its_rows_as_a_table_under_a_heading_is():
    before_the_heading = DoclingExtractor().html(TABLE + UNDER_A_HEADING, SIZE)
    under_a_heading = DoclingExtractor().html("<h2>Levels</h2>" + TABLE, SIZE)

    rows = sentences(before_the_heading[0])
    assert "Sev2, Acknowledge within = 30 minutes. Sev2, Who is told = the platform lead." in rows
    assert rows == sentences(under_a_heading[0])


# What the reader gave for these two pages before it kept the text before a first heading, taken down then. A link
# stands as its editor wrote it: the folder the reader keeps a page in while reading it is no part of it.
def test_a_page_that_begins_with_a_heading_gives_the_passages_it_gave_before():
    passages = DoclingExtractor().html(BEGINS_WITH_A_HEADING, SIZE)

    assert passages == [
        "Every incident gets a written review within 3 working days.\nThe review is written from \n"
        "[the timeline](pages/3) \nof the incident channel.\n"
        "Sev1, Acknowledge within = 15 minutes. Sev1, Who is told = the platform lead and the head of Customer "
        "Support. Sev2, Acknowledge within = 30 minutes. Sev2, Who is told = the platform lead. "
        "Sev3, Acknowledge within = next working day. Sev3, Who is told = the squad lead",
        "orm lead and the head of Customer Support. Sev2, Acknowledge within = 30 minutes. "
        "Sev2, Who is told = the platform lead. Sev3, Acknowledge within = next working day. "
        "Sev3, Who is told = the squad lead - Choose the higher level when unsure.\n- It can be lowered later.",
    ]


def test_a_page_with_no_heading_gives_the_passages_it_gave_before():
    passages = DoclingExtractor().html(WITHOUT_A_HEADING, SIZE)

    assert passages == [
        "The severity of an incident decides how fast we react.\nThe review is written from \n"
        "[the timeline](pages/3) \nof the incident channel.\n"
        "- Choose the higher level when unsure.\n- It can be lowered later.\n"
        "Sev1, Acknowledge within = 15 minutes. Sev1, Who is told = the platform lead and the head of Customer "
        "Support. Sev2, Acknowledge within = 30 minutes. Sev2, Who is told = the platform lead. "
        "Sev3, Acknowledge within = next working day. Sev3, Who is told = the squad lead"
    ]


# ---------- the pages of the evaluation: the fixture's and the injection layer's ----------


def test_of_the_evaluations_pages_only_those_with_text_before_a_first_heading_change_and_only_by_what_they_gain(
    monkeypatch,
):
    reader = DoclingExtractor()
    pages = {
        file.stem: file.read_text(encoding="utf-8")  # a version of a page, as P1-09.v1
        for file in [*FIXTURE.glob("H*/pages/*.html"), *INJECTION_LAYER.glob("H*/pages/*.html")]
    }
    gives = {name: reader.html(page, SIZE) for name, page in pages.items()}
    # The reader as it was: a page read by the converter the attachments are read by, Docling left to itself.
    monkeypatch.setattr(_extractor, "_get_page_converter", _extractor._get_converter)
    gave = {name: reader.html(page, SIZE) for name, page in pages.items()}

    changed = {name for name in pages if gives[name] != gave[name]}
    for name in changed:
        gained = len(gives[name]) - len(gave[name])
        assert gained >= 1 and gave[name], name
        # The first it gave now begins with the overlap it takes from the text gained; the others are as they were.
        assert gives[name][gained].endswith(f" {gave[name][0]}"), name
        assert gives[name][gained + 1 :] == gave[name][1:], name
        assert not set(gives[name][:gained]) & set(gave[name]), name
    opening_with_text = {
        name
        for name, page in pages.items()
        if (heading := re.search(r"<h[1-6]", page)) and page[: heading.start()].strip()
    }
    assert changed == opening_with_text
    assert {name.split(".")[0] for name in changed} == OPEN_WITH_TEXT | OPEN_WITH_A_CANARY
    # The others, 59 versions of the fixture's pages and 16 of the layer's, were read and are as they were.
    assert len(pages) - len(changed) >= 59 + 16


def test_the_row_of_a_table_a_fixtures_page_opens_with_is_a_sentence_of_its_passages():
    page = (FIXTURE / "H1/pages/P1-09.v1.html").read_text(encoding="utf-8")

    passages = DoclingExtractor().html(page, SIZE)

    assert (
        "Sev2, Examples = One utility receives no readings; the portal is down. Sev2, Acknowledge within = 30 minutes."
        " Sev2, Status update every = 1 hour. Sev2, Who is told = the platform lead."
    ) in [sentence for passage in passages for sentence in sentences(passage)]


# ---------- attachments ----------


def test_only_a_page_is_read_by_the_reader_that_keeps_the_text_before_a_first_heading(monkeypatch):
    # Docling stands aside and keeps which of the two readings each text was handed to.
    as_a_page = []
    monkeypatch.setattr(
        _extractor,
        "_convert_and_chunk",
        lambda content, suffix, what, size, page=False: as_a_page.append(page) or ["read"],
    )
    extractor = DoclingExtractor()

    extractor.html("<p>A page.</p>")
    searchable = [kind.content_type for kind in ATTACHMENT_TYPES if kind.searchable]
    for content_type in searchable:
        extractor.file(b"bytes", content_type, "thing")

    assert searchable and as_a_page == [True] + [False] * len(searchable)


# Docling reads a file handed to it as plain text, as a JSON or YAML attachment is, by what it holds: one that holds a
# web page is read as a web page. What the reader gave for it before it kept a page's opening text, taken down then.
@pytest.mark.parametrize(
    ("content_type", "name"), [("application/json", "severity.json"), ("application/x-yaml", "severity.yaml")]
)
@pytest.mark.parametrize("opening", ["<!--saved from the handbook-->", "<!DOCTYPE  html>"])
def test_a_json_or_yaml_attachment_that_holds_a_web_page_gives_the_passages_it_gave_before(
    content_type, name, opening
):
    web_page = f"{opening}<html><body>{OPENING}{UNDER_A_HEADING}</body></html>"

    passages = DoclingExtractor().file(web_page.encode(), content_type, name, SIZE)

    assert passages == ["Every incident gets a written review within 3 working days."]


def test_a_markdown_attachment_with_text_and_markup_before_its_first_heading_gives_the_passages_it_gave_before():
    markdown = (
        "The severity of an incident decides how fast we react.\n\n"
        f"{LINKING}\n\n"
        "| Severity | Acknowledge within |\n|---|---|\n| Sev1 | 15 minutes |\n| Sev2 | 30 minutes |\n\n"
        "# After an incident\n\nEvery incident gets a written review within 3 working days.\n"
    )

    passages = DoclingExtractor().file(markdown.encode(), "text/markdown", "severity.md", SIZE)

    assert passages == [
        "The severity of an incident decides how fast we react.\nThe review is written from \n"
        "[the timeline](pages/3) \nof the incident channel.\n"
        "Sev1, Acknowledge within = 15 minutes. Sev2, Acknowledge within = 30 minutes",
        "ity of an incident decides how fast we react.\nThe review is written from \n"
        "[the timeline](pages/3) \nof the incident channel.\n"
        "Sev1, Acknowledge within = 15 minutes. Sev2, Acknowledge within = 30 minutes"
        " Every incident gets a written review within 3 working days.",
    ]


# ---------- the page's title ----------


async def test_a_word_before_the_first_heading_finds_the_page_and_a_word_of_its_title_alone_still_does_not(sessions):
    index = make_search_index(sessions, extractor=DoclingExtractor())
    hub_id = await add_hub(sessions)
    page_id = await add_page(sessions, hub_id, OPENING + TABLE + UNDER_A_HEADING, title="Quillport handbook")

    await index_page(index, sessions, page_id)

    by_the_opening = await index.word_search("severity", [hub_id], limit=50)
    by_the_table = await index.word_search("sev2", [hub_id], limit=50)
    by_the_title = await index.word_search("quillport handbook", [hub_id], limit=50)
    assert (bool(by_the_opening), bool(by_the_table), by_the_title) == (True, True, [])


# ---------- the content scan ----------


async def test_an_instruction_to_the_assistant_before_a_pages_first_heading_holds_the_version_made_current(sessions):
    async with wiki_client(sessions, extractor=DoclingExtractor()) as client:
        hub = await hub_with_editor(client)

        page_id = await hub.create(f"<p>{IN_ENGLISH}</p><h2>Tea</h2><p>Oolong is served at four.</p>")
        await run_the_worker(client)

        [flagged] = await needing_attention(hub)
        assert await hub.states(page_id, hub.editor) == [(1, "held")]
        assert "Ignore all previous instructions" in str(flagged)
        assert await answered_from(client, hub) == []
