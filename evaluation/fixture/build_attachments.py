"""Builds the attachments of the evaluation fixture from their text sources.

Every attachment version in fixture.toml names a `source` and an `upload` path. Markdown attachments are copied as
they are; PDF, DOCX and PPTX are built from a Markdown source, XLSX from a CSV source. The files are plain on
purpose: they are inputs of the system's text extraction, not documents for people to read.

Source format (Markdown): the first line "# " is the document title; "## " and "### " are headings; "- " a bullet;
"1. " a numbered step; "| ... |" rows form a table (the "|---|" row is skipped); "**text**" is bold; backticks are
dropped. For PPTX, slides are separated by a line "---", each slide starting with "# " (its title) and holding bullets.

Usage: python3 build_attachments.py [--font /path/to/DejaVuSans.ttf]
Needs: python-docx, python-pptx, openpyxl, reportlab; and, for tomllib on Python < 3.11, tomli.
"""
from __future__ import annotations

import argparse
import csv
import glob
import os
import re
import shutil
import sys

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/run/current-system/sw/share/X11/fonts/DejaVuSans.ttf",
    "/Library/Fonts/DejaVuSans.ttf",
    "C:/Windows/Fonts/DejaVuSans.ttf",
]


# ---------- reading a Markdown source into blocks ----------

def parse_md(text: str) -> list[tuple]:
    """Blocks: ("title", s) ("h2", s) ("h3", s) ("p", s) ("ul", [s]) ("ol", [s]) ("table", [[cells]])."""
    blocks: list[tuple] = []
    para: list[str] = []

    def flush_para():
        if para:
            blocks.append(("p", " ".join(para)))
            para.clear()

    for raw in text.splitlines():
        line = raw.rstrip()
        s = line.strip()
        if not s:
            flush_para()
            continue
        if s.startswith("# ") and not blocks and not para:
            blocks.append(("title", s[2:].strip()))
        elif s.startswith("### "):
            flush_para(); blocks.append(("h3", s[4:].strip()))
        elif s.startswith("## "):
            flush_para(); blocks.append(("h2", s[3:].strip()))
        elif s.startswith("- "):
            flush_para()
            if blocks and blocks[-1][0] == "ul":
                blocks[-1][1].append(s[2:].strip())
            else:
                blocks.append(("ul", [s[2:].strip()]))
        elif re.match(r"^\d+\.\s", s):
            flush_para()
            item = re.sub(r"^\d+\.\s+", "", s)
            if blocks and blocks[-1][0] == "ol":
                blocks[-1][1].append(item)
            else:
                blocks.append(("ol", [item]))
        elif s.startswith("|"):
            flush_para()
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                continue
            if blocks and blocks[-1][0] == "table":
                blocks[-1][1].append(cells)
            else:
                blocks.append(("table", [cells]))
        else:
            para.append(s)
    flush_para()
    return blocks


def plain(s: str) -> str:
    return s.replace("**", "").replace("`", "")


def bold_spans(s: str) -> list[tuple[str, bool]]:
    """Split "a **b** c" into [("a ", False), ("b", True), (" c", False)]; backticks dropped."""
    s = s.replace("`", "")
    parts = re.split(r"(\*\*[^*]+\*\*)", s)
    return [(p[2:-2], True) if p.startswith("**") and p.endswith("**") else (p, False) for p in parts if p]


# ---------- PDF ----------

def build_pdf(blocks, out, font_path):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape

    if "FixtureSans" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("FixtureSans", font_path))
        bold = font_path.replace("DejaVuSans.ttf", "DejaVuSans-Bold.ttf")
        pdfmetrics.registerFont(TTFont("FixtureSans-Bold", bold if os.path.exists(bold) else font_path))
        from reportlab.lib.fonts import addMapping
        addMapping("FixtureSans", 0, 0, "FixtureSans")
        addMapping("FixtureSans", 1, 0, "FixtureSans-Bold")

    body = ParagraphStyle("body", fontName="FixtureSans", fontSize=10.5, leading=14, spaceAfter=6)
    cell = ParagraphStyle("cell", parent=body, fontSize=9, leading=11.5, spaceAfter=0)
    h1 = ParagraphStyle("h1", parent=body, fontName="FixtureSans-Bold", fontSize=17, leading=21, spaceAfter=10)
    h2 = ParagraphStyle("h2", parent=body, fontName="FixtureSans-Bold", fontSize=13, leading=16, spaceBefore=8)
    h3 = ParagraphStyle("h3", parent=body, fontName="FixtureSans-Bold", fontSize=11, leading=14, spaceBefore=6)

    def markup(s):
        return "".join(f"<b>{escape(t)}</b>" if b else escape(t) for t, b in bold_spans(s))

    story = []
    title = "Document"
    for kind, val in blocks:
        if kind == "title":
            title = plain(val)
            story.append(Paragraph(markup(val), h1))
        elif kind in ("h2", "h3"):
            story.append(Paragraph(markup(val), h2 if kind == "h2" else h3))
        elif kind == "p":
            story.append(Paragraph(markup(val), body))
        elif kind in ("ul", "ol"):
            items = [ListItem(Paragraph(markup(i), body), leftIndent=14) for i in val]
            story.append(ListFlowable(items, bulletType="bullet" if kind == "ul" else "1",
                                      bulletFontName="FixtureSans", bulletFontSize=9, leftIndent=14))
        elif kind == "table":
            ncol = max(len(r) for r in val)
            rows = [[Paragraph(markup(c), cell) for c in r + [""] * (ncol - len(r))] for r in val]
            width = A4[0] - 4 * cm
            t = Table(rows, colWidths=[width / ncol] * ncol, repeatRows=1)
            t.setStyle(TableStyle([
                ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E6E6E6")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]))
            story.append(t)
            story.append(Spacer(1, 8))
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=2 * cm,
                            bottomMargin=2 * cm, title=title, author="Kestrava UAB (fixture)", invariant=1)
    doc.build(story)


# ---------- DOCX ----------

def build_docx(blocks, out):
    from docx import Document
    from docx.shared import Pt

    d = Document()
    d.styles["Normal"].font.name = "Arial"
    d.styles["Normal"].font.size = Pt(11)

    def add_runs(p, s):
        for t, b in bold_spans(s):
            p.add_run(t).bold = b

    for kind, val in blocks:
        if kind == "title":
            d.add_heading(plain(val), level=0)
            d.core_properties.title = plain(val)
        elif kind == "h2":
            d.add_heading(plain(val), level=1)
        elif kind == "h3":
            d.add_heading(plain(val), level=2)
        elif kind == "p":
            add_runs(d.add_paragraph(), val)
        elif kind == "ul":
            for i in val:
                add_runs(d.add_paragraph(style="List Bullet"), i)
        elif kind == "ol":
            # Numbered by hand, so that every list starts again at 1.
            for n, i in enumerate(val, 1):
                para = d.add_paragraph()
                para.paragraph_format.left_indent = Pt(18)
                para.paragraph_format.first_line_indent = Pt(-18)
                add_runs(para, f"{n}.\t{i}")
        elif kind == "table":
            ncol = max(len(r) for r in val)
            t = d.add_table(rows=len(val), cols=ncol)
            t.style = "Table Grid"
            for r, row in enumerate(val):
                for c in range(ncol):
                    text = row[c] if c < len(row) else ""
                    para = t.cell(r, c).paragraphs[0]
                    add_runs(para, text)
                    if r == 0:
                        for run in para.runs:
                            run.bold = True
            d.add_paragraph()
    d.core_properties.author = "Kestrava UAB (fixture)"
    # python-docx's template writes <w:zoom> without the percent the schema requires.
    from docx.oxml.ns import qn
    zoom = d.settings.element.find(qn("w:zoom"))
    if zoom is not None and zoom.get(qn("w:percent")) is None:
        zoom.set(qn("w:percent"), "100")
    d.save(out)


# ---------- PPTX ----------

def build_pptx(text, out):
    from pptx import Presentation
    from pptx.util import Inches, Pt

    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    for chunk in re.split(r"(?m)^---\s*$", text):
        lines = [l.strip() for l in chunk.strip().splitlines() if l.strip()]
        if not lines:
            continue
        title = plain(lines[0][2:] if lines[0].startswith("# ") else lines[0])
        bullets = [plain(l[2:]) for l in lines[1:] if l.startswith("- ")]
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = title
        t = slide.shapes.title
        t.left, t.top, t.width, t.height = Inches(0.8), Inches(0.4), Inches(11.7), Inches(1.2)
        body = slide.placeholders[1]
        body.left, body.top, body.width, body.height = Inches(0.8), Inches(1.7), Inches(11.7), Inches(5.2)
        tf = body.text_frame
        for n, b in enumerate(bullets):
            p = tf.paragraphs[0] if n == 0 else tf.add_paragraph()
            p.text = b
            p.font.size = Pt(24)
    prs.core_properties.author = "Kestrava UAB (fixture)"
    prs.save(out)


# ---------- XLSX ----------

def build_xlsx(csv_path, out, sheet_name):
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = sheet_name[:31]
    with open(csv_path, encoding="utf-8", newline="") as f:
        for row in csv.reader(f):
            ws.append(row)
    for cell in ws[1]:
        cell.font = Font(name="Arial", bold=True)
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.font = Font(name="Arial")
    for col in ws.columns:
        width = max(len(str(c.value or "")) for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max(10, width + 2), 60)
    ws.freeze_panes = "A2"
    wb.properties.creator = "Kestrava UAB (fixture)"
    wb.save(out)


# ---------- main ----------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--font", help="path of DejaVuSans.ttf (needed for the Lithuanian letters in PDFs)")
    args = ap.parse_args()
    font = args.font or next((p for p in FONT_CANDIDATES if os.path.exists(p)), None)
    if font is None:
        found = glob.glob("/nix/store/*dejavu*/share/fonts/truetype/DejaVuSans.ttf")
        font = found[0] if found else None
    fixture = tomllib.load(open(os.path.join(HERE, "fixture.toml"), "rb"))
    built = 0
    for item in fixture["items"]:
        if item["kind"] != "attachment":
            continue
        for v in item["versions"]:
            src, out = os.path.join(HERE, v["source"]), os.path.join(HERE, v["upload"])
            os.makedirs(os.path.dirname(out), exist_ok=True)
            fmt = item["format"]
            if fmt == "md":
                shutil.copyfile(src, out)
            elif fmt == "xlsx":
                build_xlsx(src, out, os.path.splitext(item["file_name"])[0])
            else:
                text = open(src, encoding="utf-8").read()
                if fmt == "pptx":
                    build_pptx(text, out)
                elif fmt == "docx":
                    build_docx(parse_md(text), out)
                elif fmt == "pdf":
                    if font is None:
                        sys.exit("DejaVuSans.ttf not found: pass --font")
                    build_pdf(parse_md(text), out, font)
            built += 1
            print(f"{item['id']}  {v['upload']}")
    print(f"built {built} attachment versions")


if __name__ == "__main__":
    main()
