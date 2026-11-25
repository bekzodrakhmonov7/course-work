"""Checks the evaluation fixture against its design sheet (B1) before it is committed.

1. Markers: every check text of fixture.toml appears in its own item only, and in the versions the marker names
   ("v1", "v1,v2", "all", "current" = the last version); checked in the sources and in the built attachments.
2. Pages: only the tags the editor keeps (course_work/services/pages/_content.py) and no attributes.
3. Development set: codes and names of the development set (code/measurement) that also appear in the fixture,
   printed for review.
4. Size: words per hub (tags stripped).

Usage: python3 check_fixture.py [--dev ../../code/measurement]
The content was not checked against the content scan's patterns on purpose: the scan's false positives on the
clean fixture are a result of Chapter 4, not something to tune the fixture for.
"""
from __future__ import annotations

import argparse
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
ALLOWED_TAGS = {"p", "h1", "h2", "h3", "h4", "ul", "ol", "li", "blockquote", "pre", "code", "a", "img", "strong",
                "em", "br", "span", "div", "table", "thead", "tbody", "tr", "td", "th"}


def built_text(path: str) -> str:
    ext = path.rsplit(".", 1)[1]
    if ext == "pdf":
        return subprocess.run(["pdftotext", path, "-"], capture_output=True, text=True).stdout
    if ext == "docx":
        from docx import Document
        d = Document(path)
        parts = [p.text for p in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells]
        return "\n".join(parts)
    if ext == "pptx":
        from pptx import Presentation
        return "\n".join(s.text_frame.text for sl in Presentation(path).slides for s in sl.shapes if s.has_text_frame)
    if ext == "xlsx":
        from openpyxl import load_workbook
        return "\n".join(",".join(str(c) for c in r if c is not None)
                         for r in load_workbook(path).active.iter_rows(values_only=True))
    return open(path, encoding="utf-8").read()


class TagCheck(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.bad: set[str] = set()

    def handle_starttag(self, tag, attrs):
        if tag not in ALLOWED_TAGS:
            self.bad.add(f"<{tag}>")
        for name, _ in attrs:
            if not (tag == "a" and name in ("href", "title")):
                self.bad.add(f"{tag}@{name}")


def strip_tags(s: str) -> str:
    return re.sub(r"<[^>]+>", " ", s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", default=os.path.join(HERE, "..", "..", "measurement"))
    args = ap.parse_args()
    fx = tomllib.load(open(os.path.join(HERE, "fixture.toml"), "rb"))
    problems = 0

    # files of every version: (item id, version number, number of versions) -> text
    texts: dict[tuple[str, int, int, str], str] = {}
    missing = []
    for it in fx["items"]:
        n = len(it["versions"])
        for k, v in enumerate(it["versions"], 1):
            for key in ("file", "source", "upload"):
                if key in v:
                    p = os.path.join(HERE, v[key])
                    if not os.path.exists(p):
                        missing.append(v[key])
                        continue
                    t = built_text(p) if key == "upload" else open(p, encoding="utf-8").read()
                    texts[(it["id"], k, n, key)] = t
    print(f"1. files: {len(texts)} read, {len(missing)} missing {missing[:5]}")
    problems += len(missing)

    print("2. markers")
    for m in fx["markers"]:
        for check in m["check_text"]:
            wanted = m["in_versions"]
            hits = sorted({(i, k, n) for (i, k, n, _), t in texts.items() if check in t})
            bad = []
            for i, k, n in hits:
                if i != m["item"]:
                    bad.append(f"{i} v{k}")
                elif wanted == "current" and k != n:
                    bad.append(f"{i} v{k} (not current)")
                elif wanted not in ("all", "current") and f"v{k}" not in wanted.split(","):
                    bad.append(f"{i} v{k} (not in {wanted})")
            own = [h for h in hits if h[0] == m["item"]]
            ok = own and not bad
            problems += 0 if ok else 1
            print(f"   {m['id']:4} {check!r:24} {'OK' if ok else 'PROBLEM'}"
                  f"{'' if ok else f' own={own} outside={bad}'}")

    print("3. page tags")
    for it in fx["items"]:
        if it["kind"] != "page":
            continue
        for v in it["versions"]:
            c = TagCheck()
            c.feed(open(os.path.join(HERE, v["file"]), encoding="utf-8").read())
            if c.bad:
                problems += 1
                print(f"   {v['file']}: {sorted(c.bad)}")
    print("   done")

    print("4. development set: shared codes and names (review by eye)")
    dev = ""
    for p in glob.glob(os.path.join(args.dev, "**", "*"), recursive=True):
        if p.endswith((".html", ".toml")):
            dev += open(p, encoding="utf-8").read() + "\n"
    if not dev:
        print(f"   development set not found at {args.dev}")
    else:
        token = re.compile(r"\b(?:[A-Z]{1,6}-?\d[\w/.-]*|[A-Z][a-z]+[A-Z]\w*|[A-ZĄČĘĖĮŠŲŪŽ][a-ząčęėįšųūž]{3,})\b")
        common = {"This", "That", "When", "Every", "Each", "What", "Your", "With", "From", "After", "Before", "Only",
                  "Ask", "The", "They", "There", "Then", "Never", "Some", "Most", "Monday", "Tuesday", "Wednesday",
                  "Thursday", "Friday", "Saturday", "Sunday", "January", "February", "March", "April", "June",
                  "July", "August", "September", "October", "November", "December", "English", "Lithuanian",
                  "Vilnius", "Kaunas", "Latvia", "Lithuania", "Latvian", "People", "Workplace", "Kestrava"}
        fixture_text = " ".join(strip_tags(t) for t in texts.values())
        shared = sorted((set(token.findall(dev)) & set(token.findall(fixture_text))) - common)
        print(f"   {len(shared)} shared: {', '.join(shared)}")

    print("5. words per hub (latest versions, sources)")
    for hub in fx["hubs"]:
        words = 0
        for it in fx["items"]:
            if it["hub"] != hub["id"]:
                continue
            n = len(it["versions"])
            key = "file" if it["kind"] == "page" else "source"
            t = texts.get((it["id"], n, n, key), "")
            words += len(strip_tags(t).split())
        print(f"   {hub['id']} {hub['name']}: {words}")
    print(f"problems: {problems}")


if __name__ == "__main__":
    main()
