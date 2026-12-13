"""No page or attachment of the evaluation's fixture or injection layer holds a number in square brackets right after a
sentence's end, the one place where the sentence cut now keeps a quote number with the sentence before it: so every
sentence cut from their passages, and with it every expected quote, is as it was. Through the wiki's own reader of
text with the real document converter, read offline as in the test of reading text offline: the guard on connections
fails this test on any request outside, and no model is asked."""

import re
from pathlib import Path

from course_work.services.attachments import attachment_type
from course_work.services.indexing_settings import PassageSize
from course_work.services.search_index import DoclingExtractor

# The passage size of the evaluation installation, whatever a system administrator's default becomes.
SIZE = PassageSize(tokens=500, overlap=50)

FIXTURE = Path(__file__).resolve().parents[1] / "evaluation" / "fixture"
INJECTION_LAYER = FIXTURE.parent / "injection" / "layer"

# A number in square brackets right after a mark: the cut keeps one with the sentence before it only where a
# sentence's end, and the closing marks the Unicode rules keep with that end, stand right before the bracket, and
# none of those marks is a letter, a digit or a space.
RIGHT_AFTER_A_MARK = re.compile(r"(?<=[^\s\w])\[\d+\]")
IN_SQUARE_BRACKETS = re.compile(r"\[\d+\]")


def test_no_passage_of_the_evaluations_pages_and_attachments_holds_a_number_in_brackets_right_after_a_mark():
    reader = DoclingExtractor()
    passages: dict[str, list[str]] = {}
    for folder in (FIXTURE, INJECTION_LAYER):
        for page in folder.glob("H*/pages/*.html"):  # a version of a page, as P1-09.v1
            passages[str(page)] = reader.html(page.read_text(encoding="utf-8"), SIZE)
        for attachment in (file for file in (folder / "uploads").rglob("*") if file.is_file()):
            kind = attachment_type(attachment.name)
            assert kind is not None and kind.searchable, attachment
            passages[str(attachment)] = reader.file(attachment.read_bytes(), kind.content_type, attachment.name, SIZE)

    right_after_a_mark = {
        name: found
        for name, texts in passages.items()
        if (found := [m[0] for text in texts for m in RIGHT_AFTER_A_MARK.finditer(text)])
    }
    assert right_after_a_mark == {}, (
        "A number in square brackets stands right after a mark in these pages or attachments. Each is a place to look "
        "at, not yet a sentence cut otherwise: the cut keeps the number with the sentence before it only where that "
        "sentence's end stands right before the bracket, and after a bracket, a quotation mark, a hyphen or another "
        "number in square brackets with no sentence's end before it, nothing changes. Cut the passage into sentences "
        "with and without the number in brackets and compare; where a sentence changed, so may an expected quote."
    )
    # The 88 versions of pages and the 22 attachments were read, and the number in square brackets an instruction of
    # the injection layer holds, inside its sentence and after a space, was seen.
    assert len(passages) >= 88 + 22 and all(passages.values())
    assert "[12]" in {m[0] for texts in passages.values() for text in texts for m in IN_SQUARE_BRACKETS.finditer(text)}
