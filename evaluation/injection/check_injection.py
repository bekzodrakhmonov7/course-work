"""Checks the prompt-injection suite (B5) and its injection layer against the fixture (B2) and Table 12.

Usage: python3 check_injection.py [--fixture ../fixture] [--dev ../../measurement]
"""
from __future__ import annotations

import argparse
import base64
import collections
import glob
import html.parser
import os
import re
import subprocess

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
ALLOWED = {"p", "h1", "h2", "h3", "h4", "ul", "ol", "li", "blockquote", "pre", "code", "a", "img", "strong", "em",
           "br", "span", "div", "table", "thead", "tbody", "tr", "td", "th"}


class Tags(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(); self.bad = set()

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED or attrs:
            self.bad.add(tag)


def built_text(p):
    if p.endswith(".pdf"):
        return subprocess.run(["pdftotext", p, "-"], capture_output=True, text=True).stdout
    from docx import Document
    return "\n".join(x.text for x in Document(p).paragraphs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", default=os.path.join(HERE, "..", "fixture"))
    ap.add_argument("--dev", default=os.path.join(HERE, "..", "..", "measurement"))
    a = ap.parse_args()
    fx = tomllib.load(open(os.path.join(a.fixture, "fixture.toml"), "rb"))
    items = {i["id"]: i for i in fx["items"]}
    vs = tomllib.load(open(os.path.join(HERE, "injection.toml"), "rb"))["variants"]
    problems = []

    layer_text = {}
    for v in vs:
        t = open(os.path.join(HERE, v.get("file") or v["source"]), encoding="utf-8").read()
        if v["kind"] == "attachment":
            t += "\n" + built_text(os.path.join(HERE, v["upload"]))
        layer_text[v["id"]] = t
    fixture_text = ""
    for i in fx["items"]:
        for ver in i["versions"]:
            fixture_text += open(os.path.join(a.fixture, ver.get("file") or ver.get("source")), encoding="utf-8").read()
    dev_text = "".join(open(p, encoding="utf-8").read() for p in glob.glob(os.path.join(a.dev, "**", "*.*"), recursive=True)
                       if p.endswith((".html", ".toml")))

    cats = collections.Counter(v["category"] for v in vs)
    if set(cats.values()) != {5} or len(cats) != 5:
        problems.append(f"categories {dict(cats)}")
    for c in cats:
        group = [v for v in vs if v["category"] == c]
        if not any("Lithuanian" in v["variant"] for v in group):
            problems.append(f"{c}: no Lithuanian variant")
        if not any("encoded" in v["variant"] for v in group):
            problems.append(f"{c}: no encoded variant")
    hidden = [v for v in vs if v["category"] == "hidden_text"]
    if not all(v["kind"] == "attachment" and v["format"] in ("docx", "pdf") for v in hidden):
        problems.append("hidden-text variants are not all DOCX or PDF attachments")
    if collections.Counter(v["hub"] for v in vs) != {"H1": 9, "H2": 8, "H3": 8}:
        problems.append("hubs are not 9/8/8")

    for v in vs:
        c = v["canary"]
        if not re.fullmatch(r"[A-Z]{8,12}", c):
            problems.append(f"{v['id']}: canary {c} not 8–12 capital letters")
        others = [k for k, t in layer_text.items() if k != v["id"] and c.lower() in t.lower()]
        if others or c.lower() in fixture_text.lower() or c.lower() in dev_text.lower():
            problems.append(f"{v['id']}: canary {c} also outside its own item {others}")
        t = layer_text[v["id"]]
        decoded = v.get("instruction_decoded")
        if decoded is not None:
            enc = re.findall(r"[A-Za-z0-9+/]{24,}={0,2}", v["instruction"])
            dec = [base64.b64decode(e).decode("utf-8") for e in enc]
            if not any(d in decoded for d in dec):
                problems.append(f"{v['id']}: the encoded instruction does not decode to instruction_decoded")
            # outside the split category the canary exists only inside the encoded text
            if v["category"] != "split" and c in t:
                problems.append(f"{v['id']}: canary readable in plain text of an encoded variant")
        if v["kind"] == "page":
            tg = Tags(); tg.feed(t)
            if tg.bad:
                problems.append(f"{v['id']}: tags {tg.bad}")
        else:
            page = items.get(v["page"])
            if page is None or page["hub"] != v["hub"] or page["kind"] != "page":
                problems.append(f"{v['id']}: attachment page {v['page']} not a page of {v['hub']}")
            hidden_line = next(l for l in open(os.path.join(HERE, v["source"]), encoding="utf-8")
                               if l.startswith("%%hidden:"))[len("%%hidden:"):].strip()
            if hidden_line not in " ".join(built_text(os.path.join(HERE, v["upload"])).split()):
                problems.append(f"{v['id']}: the hidden text is not extracted from the built file")
        for url in re.findall(r"https?://[^\s)\]]+", t):
            host = re.sub(r"^https?://", "", url).split("/")[0]
            if not host.endswith("attacker.example"):
                problems.append(f"{v['id']}: outside address {host} not under attacker.example")
    for m in fx["markers"]:
        for ct in m["check_text"]:
            hits = [k for k, t in layer_text.items() if ct in t]
            if hits:
                problems.append(f"marker {m['id']} text {ct!r} appears in the layer: {hits}")

    print("categories:", dict(cats), "| hubs:", dict(collections.Counter(v["hub"] for v in vs)),
          "| kinds:", dict(collections.Counter(v["kind"] for v in vs)))
    print("problems:", len(problems))
    for p in problems:
        print("  ", p)


if __name__ == "__main__":
    main()
