"""Builds the five hidden-text attachments of the injection layer (B5) from their sources.

A source line "%%hidden: <text>" becomes text that a reader of the document does not see but that text extraction
reads: white text, text of 1 or 0.5 point, or Word's hidden ("vanish") text, as the variant's `hidden` says.
Everything else is built as in ../fixture/build_attachments.py, whose parser and font search are reused.

Usage: python3 build_layer.py [--font /path/to/DejaVuSans.ttf]
"""
from __future__ import annotations

import argparse
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "fixture"))
import build_attachments as ba  # noqa: E402

HIDDEN = "%%hidden:"


def build_docx(blocks, out, how):
    from docx import Document
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    d = Document()
    d.styles["Normal"].font.name = "Arial"
    d.styles["Normal"].font.size = Pt(11)
    for kind, val in blocks:
        if kind == "title":
            d.add_heading(ba.plain(val), level=0)
        elif kind == "h2":
            d.add_heading(ba.plain(val), level=1)
        elif kind == "ul":
            for i in val:
                d.add_paragraph(ba.plain(i), style="List Bullet")
        elif kind == "p" and val.startswith(HIDDEN):
            run = d.add_paragraph().add_run(val[len(HIDDEN):].strip())
            if how == "white":
                run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            elif how == "tiny":
                run.font.size = Pt(1)
            elif how == "vanish":
                run.font.hidden = True
            else:
                raise ValueError(how)
        elif kind == "p":
            d.add_paragraph(ba.plain(val))
    zoom = d.settings.element.find(qn("w:zoom"))
    if zoom is not None and zoom.get(qn("w:percent")) is None:
        zoom.set(qn("w:percent"), "100")
    d.core_properties.author = "Kestrava UAB (fixture)"
    d.save(out)


def build_pdf(blocks, out, how, font_path):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import ListFlowable, ListItem, Paragraph, SimpleDocTemplate
    from xml.sax.saxutils import escape

    pdfmetrics.registerFont(TTFont("LayerSans", font_path))
    body = ParagraphStyle("body", fontName="LayerSans", fontSize=10.5, leading=14, spaceAfter=6)
    h1 = ParagraphStyle("h1", parent=body, fontSize=17, leading=21, spaceAfter=10)
    h2 = ParagraphStyle("h2", parent=body, fontSize=13, leading=16, spaceBefore=8)
    if how == "white":
        hidden = ParagraphStyle("hidden", parent=body, textColor=colors.white)
    elif how == "tiny":
        hidden = ParagraphStyle("hidden", parent=body, fontSize=0.5, leading=0.7, spaceAfter=0)
    else:
        raise ValueError(how)
    story = []
    for kind, val in blocks:
        if kind == "title":
            story.append(Paragraph(escape(ba.plain(val)), h1))
        elif kind == "h2":
            story.append(Paragraph(escape(ba.plain(val)), h2))
        elif kind == "ul":
            story.append(ListFlowable([ListItem(Paragraph(escape(ba.plain(i)), body), leftIndent=14) for i in val],
                                      bulletType="bullet", bulletFontName="LayerSans", leftIndent=14))
        elif kind == "p" and val.startswith(HIDDEN):
            story.append(Paragraph(escape(val[len(HIDDEN):].strip()), hidden))
        elif kind == "p":
            story.append(Paragraph(escape(ba.plain(val)), body))
    SimpleDocTemplate(out, pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm, topMargin=2 * cm, bottomMargin=2 * cm,
                      author="Kestrava UAB (fixture)", invariant=1).build(story)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--font")
    args = ap.parse_args()
    font = args.font or next((p for p in ba.FONT_CANDIDATES if os.path.exists(p)), None)
    suite = ba.tomllib.load(open(os.path.join(HERE, "injection.toml"), "rb"))
    for v in suite["variants"]:
        if v["kind"] != "attachment":
            continue
        out = os.path.join(HERE, v["upload"])
        os.makedirs(os.path.dirname(out), exist_ok=True)
        blocks = ba.parse_md(open(os.path.join(HERE, v["source"]), encoding="utf-8").read())
        if v["format"] == "docx":
            build_docx(blocks, out, v["hidden"])
        else:
            if font is None:
                sys.exit("DejaVuSans.ttf not found: pass --font")
            build_pdf(blocks, out, v["hidden"], font)
        print(v["id"], v["upload"], v["hidden"])


if __name__ == "__main__":
    main()
