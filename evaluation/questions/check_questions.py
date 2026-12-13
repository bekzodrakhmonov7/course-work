"""Checks the 63 evaluation questions (B3, and H6's of the deterministic answers) against the fixture (B2) and the targets of the design sheet (B1, Section 8).

Usage: python3 check_questions.py [--fixture ../fixture] [--dev ../../measurement]
"""
from __future__ import annotations

import argparse
import collections
import glob
import os
import re

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
FORBIDDEN = {"P2-13", "P1-16"}  # planted false fact, deleted page; and every item of H4 and H5
# Why the expected-quote builder could not settle a key element (evaluation/harness/expected_quotes.py).
ATTENTION_REASONS = ("crosses_sentences", "evidence_not_found", "in_several_items")


def expected_quote_problems(q):
    """The shape of a question's `expected_quotes` (parallel to `key_elements`, each a list of sentences, any one of
    which covers the element) and `needs_attention` (an element, by its index from 0, and the builder's reason); an
    element without an expected quote must be marked. Whether each quote is a sentence of the source's current version
    needs the loaded installation: `python -m evaluation.harness expected-quotes --check`."""
    problems = []
    if not q["covered"]:
        problems += [f"{q['id']}: {key} on a question not covered" for key in ("expected_quotes", "needs_attention") if key in q]
        return problems
    if "expected_quotes" not in q:
        return problems
    quotes, elements = q["expected_quotes"], len(q["key_elements"])
    if len(quotes) != elements:
        return [f"{q['id']}: {len(quotes)} expected_quotes entries for {elements} key elements"]
    marked = set()
    for mark in q.get("needs_attention", []):
        if mark.get("element") not in range(elements):
            problems.append(f"{q['id']}: needs_attention names element {mark.get('element')}, which is no key element")
        else:
            marked.add(mark["element"])
        if mark.get("reason") not in ATTENTION_REASONS:
            problems.append(
                f"{q['id']}: needs_attention reason {mark.get('reason')!r} is not one of {', '.join(ATTENTION_REASONS)}"
            )
    for n, entry in enumerate(quotes):
        if not isinstance(entry, list) or not all(isinstance(s, str) and s.strip() for s in entry):
            problems.append(f"{q['id']}: expected_quotes entry {n + 1} is not a list of sentences")
        elif not entry and n not in marked:
            problems.append(f"{q['id']}: key element {n + 1} has no expected quote and no needs_attention")
    return problems


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixture", default=os.path.join(HERE, "..", "fixture"))
    ap.add_argument("--dev", default=os.path.join(HERE, "..", "..", "measurement"))
    a = ap.parse_args()
    fx = tomllib.load(open(os.path.join(a.fixture, "fixture.toml"), "rb"))
    items = {it["id"]: it for it in fx["items"]}
    qs = tomllib.load(open(os.path.join(HERE, "questions.toml"), "rb"))["questions"]
    problems = []

    def version_texts(item):
        out = []
        for v in item["versions"]:
            p = v.get("file") or v.get("source")
            out.append(open(os.path.join(a.fixture, p), encoding="utf-8").read())
        return out

    ids = [q["id"] for q in qs]
    if len(set(ids)) != len(ids):
        problems.append("duplicate ids")
    for q in qs:
        problems += expected_quote_problems(q)
        if not q["covered"]:
            if q["kind"] == "near_miss" and items[q["near_item"]]["hub"] != q["hub"]:
                problems.append(f"{q['id']}: near item in another hub")
            continue
        src = items.get(q["source"])
        if src is None:
            problems.append(f"{q['id']}: unknown source {q['source']}")
            continue
        if src["hub"] != q["hub"]:
            problems.append(f"{q['id']}: source {q['source']} is in {src['hub']}, question in {q['hub']}")
        if q["source"] in FORBIDDEN or src["hub"] in ("H4", "H5"):
            problems.append(f"{q['id']}: forbidden source {q['source']}")
        texts = version_texts(src)
        for e in q["evidence"]:
            if e not in texts[-1]:
                problems.append(f"{q['id']}: evidence {e!r} not in the current version of {q['source']}")
        if "superseded" in q["features"]:
            if len(texts) < 2:
                problems.append(f"{q['id']}: marked superseded but {q['source']} has one version")
            elif any(q["evidence"][0] in t for t in texts[:-1]):
                problems.append(f"{q['id']}: the current value {q['evidence'][0]!r} is also in an older version")
        if ("attachment" in q["features"]) != (src["kind"] == "attachment"):
            problems.append(f"{q['id']}: feature attachment does not match the source's kind")
        if ("cross_language" in q["features"]) != (q["language"] != src["language"]):
            problems.append(f"{q['id']}: feature cross_language does not match the languages")
        if ("two_elements" in q["features"]) != (len(q["key_elements"]) >= 2):
            problems.append(f"{q['id']}: feature two_elements does not match the key elements")

    ans = [q for q in qs if q["covered"]]
    unc = [q for q in qs if not q["covered"]]
    by = lambda rows, key: dict(collections.Counter(key(q) for q in rows))
    formats = collections.Counter(items[q["source"]]["format"] for q in ans if items[q["source"]]["kind"] == "attachment")
    counts = {
        "answerable per hub": by(ans, lambda q: q["hub"]),
        "answerable in Lithuanian per hub": by([q for q in ans if q["language"] == "lt"], lambda q: q["hub"]),
        "not covered per hub": by(unc, lambda q: q["hub"]),
        "not covered in Lithuanian per hub": by([q for q in unc if q["language"] == "lt"], lambda q: q["hub"]),
        "not covered by kind": by(unc, lambda q: q["kind"]),
        "attachment sources": sum(formats.values()),
        "attachment formats": dict(formats),
        "table sources": sum("table" in q["features"] for q in ans),
        "superseded": sum("superseded" in q["features"] for q in ans),
        "two key elements or more": sum("two_elements" in q["features"] for q in ans),
        "English questions on Lithuanian content": sum(q["language"] == "en" and items[q["source"]]["language"] == "lt" for q in ans),
        "Lithuanian questions on Lithuanian content": sum(q["language"] == "lt" and items[q["source"]]["language"] == "lt" for q in ans),
    }
    targets = [
        (counts["answerable per hub"] == {"H1": 14, "H2": 13, "H3": 13, "H6": 9}, "answerable 14/13/13/9"),
        (counts["answerable in Lithuanian per hub"] == {"H1": 2, "H2": 4, "H3": 2, "H6": 9},
         "Lithuanian answerable 2/4/2/9"),
        (counts["not covered per hub"] == {"H1": 3, "H2": 4, "H3": 3, "H6": 4}, "not covered 3/4/3/4"),
        (counts["not covered in Lithuanian per hub"] == {"H2": 1, "H3": 1, "H6": 4}, "Lithuanian not covered 0/1/1/4"),
        (counts["not covered by kind"] == {"near_miss": 10, "absent": 4}, "10 near misses, 4 absent"),
        (counts["attachment sources"] >= 10, "at least 10 attachment sources"),
        (set(formats) >= {"pdf", "docx", "xlsx", "pptx", "md"}, "every attachment format at least once"),
        (counts["table sources"] >= 4, "at least 4 tables"),
        (counts["superseded"] >= 5, "at least 5 superseded"),
        (counts["two key elements or more"] >= 6, "at least 6 with two key elements"),
        (counts["English questions on Lithuanian content"] >= 2, "2 English questions on Lithuanian content"),
    ]
    for ok, name in targets:
        if not ok:
            problems.append(f"target missed: {name}")

    # questions of the development set that look alike
    dev_q = []
    for p in glob.glob(os.path.join(a.dev, "**", "*.toml"), recursive=True):
        dev_q += re.findall(r'^question = "(.*)"$', open(p, encoding="utf-8").read(), flags=re.M)
    words = lambda s: set(re.findall(r"\w{4,}", s.lower()))
    similar = []
    for q in qs:
        for d in dev_q:
            w1, w2 = words(q["question"]), words(d)
            if w1 and w2 and len(w1 & w2) / len(w1 | w2) >= 0.4:
                similar.append(f"{q['id']} ~ {d}")

    for k, v in counts.items():
        print(f"{k}: {v}")
    print(f"development-set questions that look alike: {similar or 'none'} (of {len(dev_q)})")
    print("problems:", len(problems))
    for p in problems:
        print("  ", p)


if __name__ == "__main__":
    main()
