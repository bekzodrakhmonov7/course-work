"""The text PDF of run D7 (NFR-02): "Field installation handbook", about 100 A4 pages of generated text, with three
marker sentences on pages 1, 50 and 100. It is searchable when a word search for each sentence finds its passage.

The file is written by hand, as the wiki's own tests write theirs: text drawn with the PDF's standard fonts, no image,
so that the wiki reads it without OCR. A paragraph never runs over a page break, so each marker sentence stays whole
on its page. Each marker holds a name generated text never writes; the tests hold the markers against the
evaluation set and the development set.
"""

from __future__ import annotations

import random

from evaluation.harness.generated_text import Text

TITLE = "Field installation handbook"
MARKERS = (
    "Spare lantern fuses for the mast cabinets are kept in the grey tin labelled Quorvane.",
    "Before a junction box is lifted, two fitters check that the Brellick strap is fastened.",
    "A fitter who finds a cracked Tamsick seal photographs it and leaves the cover open.",
)

# A4 in points, the margins, the fonts' sizes and the line height.
WIDTH, HEIGHT = 595.28, 841.89
MARGIN = 64
BODY, HEADING, TITLE_SIZE = 11, 13, 20
LEADING = 15
# Characters on a line of body text: Helvetica averages about half its size in width.
LINE_CHARACTERS = 84
BOTTOM = MARGIN + 24


def _wrap(text: str, width: int = LINE_CHARACTERS) -> list[str]:
    lines, line = [], ""
    for word in text.split():
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}" if line else word
    return lines + [line] if line else lines


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class _Page:
    def __init__(self, number: int) -> None:
        self.number = number
        self.y = HEIGHT - MARGIN
        self.ops: list[str] = []

    def fits(self, lines: int, gap: float) -> bool:
        return self.y - gap - lines * LEADING >= BOTTOM

    def draw(self, lines: list[str], font: str, size: float, gap: float) -> None:
        self.y -= gap
        for line in lines:
            self.y -= LEADING if size == BODY else size + 6
            self.ops.append(f"BT /{font} {size} Tf {MARGIN} {self.y:.2f} Td ({_escape(line)}) Tj ET")

    def stream(self) -> bytes:
        footer = f"BT /F1 9 Tf {MARGIN} {MARGIN - 16} Td (Page {self.number}) Tj ET"
        return "\n".join([*self.ops, footer]).encode("latin-1")


def _blocks(text: Text):
    """Endless sections: a heading block, then two to four paragraph blocks."""
    while True:
        [heading] = text.headings(1)
        yield ("heading", heading)
        for _ in range(text.rng.randint(2, 4)):
            yield ("paragraph", text.paragraph((3, 6)))


def _with_marker(paragraph: str, marker: str) -> str:
    sentences = paragraph.split(". ")
    middle = len(sentences) // 2
    return ". ".join(sentences[:middle]) + ". " + marker + " " + ". ".join(sentences[middle:])


def _lay_out(pages: int, marker_pages: tuple[int, ...], seed: int) -> list[_Page]:
    blocks = _blocks(Text(random.Random(seed)))
    markers = dict(zip(marker_pages, MARKERS))
    laid, carried = [], None
    for number in range(1, pages + 1):
        page = _Page(number)
        if number == 1:
            page.draw([TITLE], "F2", TITLE_SIZE, 0)
        marker = markers.get(number)
        while True:
            block = carried or next(blocks)
            carried = None
            kind, content = block
            marked = marker is not None and kind == "paragraph"
            lines = _wrap(_with_marker(content, marker) if marked else content)
            gap = LEADING * (1.5 if kind == "heading" else 0.6)
            # A heading is kept with the first lines of the paragraph after it.
            needed = len(lines) + (3 if kind == "heading" else 0)
            if not page.fits(needed, gap):
                carried = block
                break
            page.draw(lines, "F2" if kind == "heading" else "F1", HEADING if kind == "heading" else BODY, gap)
            if marked:
                marker = None
        if marker:
            raise RuntimeError(f"The marker of page {number} found no room")
        laid.append(page)
    return laid


def build_handbook(*, pages: int = 100, marker_pages: tuple[int, ...] = (1, 50, 100), seed: int = 2026) -> bytes:
    """The handbook's PDF: `pages` A4 pages, the three markers on `marker_pages`, its text drawn from `seed`."""
    laid = _lay_out(pages, marker_pages, seed)
    fonts = 3 + 2 * pages  # objects: 1 catalog, 2 pages, 3 info, then a page and its content per page, two fonts
    objects: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [%s] /Count %d >>" % (" ".join(f"{4 + 2 * n} 0 R" for n in range(pages)).encode(), pages),
        b"<< /Title (%s) /Producer (evaluation harness) >>" % TITLE.encode(),
    ]
    for n, page in enumerate(laid):
        content = page.stream()
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Contents %d 0 R"
            b" /Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> >> >>"
            % (WIDTH, HEIGHT, 5 + 2 * n, fonts + 1, fonts + 2)
        )
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content))
    for base in (b"Helvetica", b"Helvetica-Bold"):
        objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>" % base)

    pdf, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(pdf))
        pdf += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(pdf)
    pdf += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    pdf += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    pdf += b"trailer\n<< /Size %d /Root 1 0 R /Info 3 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return pdf
