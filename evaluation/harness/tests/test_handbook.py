"""The 100-page text PDF of run D7, "Field installation handbook": built from text, its three marker sentences on
pages 1, 50 and 100 and nowhere else, and each found whole in one passage when the wiki reads the file."""

import re
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
import pytest

from evaluation.harness.generated_text import VOCABULARY, words
from evaluation.harness.handbook import MARKERS, build_handbook

ROOT = Path(__file__).resolve().parents[3]


def page_texts(pdf: bytes) -> list[str]:
    document = pdfium.PdfDocument(pdf)
    texts = []
    for page in document:
        text = page.get_textpage().get_text_range()
        # pdfium breaks lines with CR LF; the sentences are looked for across line ends.
        texts.append(re.sub(r"\s+", " ", text))
    return texts


def test_the_handbook_has_a_hundred_a4_pages_of_text_and_no_image():
    pdf = build_handbook()
    document = pdfium.PdfDocument(pdf)
    assert len(document) == 100
    for page in document:
        assert [round(x) for x in page.get_size()] == [595, 842]
        kinds = {obj.type for obj in page.get_objects()}
        assert kinds == {pdfium_c.FPDF_PAGEOBJ_TEXT}
    assert all(len(text.split()) > 200 for text in page_texts(pdf))


def test_each_marker_sentence_is_on_its_page_and_nowhere_else_in_the_handbook():
    texts = page_texts(build_handbook())
    for marker, page in zip(MARKERS, (1, 50, 100)):
        assert [n for n, text in enumerate(texts, start=1) if marker in text] == [page]
        assert sum(text.count(marker) for text in texts) == 1


def test_the_same_seed_builds_the_same_handbook():
    assert build_handbook(seed=3) == build_handbook(seed=3)


def test_the_marker_sentences_appear_nowhere_in_the_evaluation_set_the_development_set_or_generated_text():
    for marker in MARKERS:
        assert not re.search(r"\d", marker)
        # A word that generated text never writes, so that neither the volume nor the handbook's own text holds it.
        assert [w for w in words(marker) if w not in VOCABULARY]
    folders = [ROOT / "evaluation", ROOT / "measurement"]
    for folder in folders:
        for path in folder.rglob("*"):
            if not path.is_file() or "harness" in path.parts or "runs" in path.parts:
                continue
            content = path.read_bytes().decode("utf-8", errors="ignore")
            for marker in MARKERS:
                assert marker not in content, path
                for name in re.findall(r"(?<=\w )[A-Z][a-z]+", marker):
                    assert name.lower() not in content.lower(), (name, path)


@pytest.fixture
def wiki_settings(monkeypatch):
    monkeypatch.setenv("WIKI_JWT_SECRET_KEY", "a" * 64)
    from course_work.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_the_wiki_finds_each_marker_sentence_whole_in_one_passage(wiki_settings):
    from course_work.services.search_index import DoclingExtractor

    pdf = build_handbook(pages=3, marker_pages=(1, 2, 3))
    passages = [re.sub(r"\s+", " ", p) for p in DoclingExtractor().file(pdf, "application/pdf", "handbook.pdf")]
    for marker in MARKERS:
        assert len([p for p in passages if marker in p]) >= 1
        # The overlap repeats the end of a passage at the start of the next: the sentence is whole in its own.
        assert len([p for p in passages if marker in p]) <= 2
