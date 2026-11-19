"""The tokenizer that cuts text into passages and the document converter's models are fetched when the wiki is
installed (README, "Setup") and read offline afterwards: the guard on connections fails these tests on any request
outside. The converter reads a PDF with OCR switched off, so it needs only its layout and table models."""

import pytest

from course_work.config import get_settings
from course_work.services.search_index import DoclingExtractor, ExtractionError
from course_work.services.search_index import _extractor


def a_pdf(text: str) -> bytes:
    """A one-page PDF whose text can be selected."""
    content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    pdf, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    pdf += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    pdf += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return pdf


def test_a_page_is_cut_into_passages_offline():
    passages = DoclingExtractor().html("<p>The backup tapes are rotated every Friday.</p>")

    assert any("backup tapes are rotated every Friday" in passage for passage in passages)


def test_a_pdf_is_read_offline_with_ocr_switched_off():
    passages = DoclingExtractor().file(a_pdf("The backup tapes are rotated every Friday."), "application/pdf")

    assert any("backup tapes are rotated every Friday" in passage for passage in passages)


def test_a_tokenizer_that_was_not_fetched_is_the_wikis_failure_and_not_the_pages(monkeypatch):
    # Not an ExtractionError, which ends the version as unreadable: the version waits and is tried again (ADR 0013).
    monkeypatch.setattr(get_settings(), "ai_chunk_tokenizer", "nobody/a-tokenizer-never-fetched")
    monkeypatch.setattr(_extractor, "_chunker", None)

    with pytest.raises(Exception) as failure:
        DoclingExtractor().html("<p>The backup tapes are rotated every Friday.</p>")

    assert not isinstance(failure.value, ExtractionError)
