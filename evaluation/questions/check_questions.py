"""Checks a question file of the evaluation against the fixture (B2) and against the counts that file is held to.

One check serves both files (spec "complex questions", "Stage 1: the question set"): it is given the file and its
counts. The frozen file's counts are the targets of the design sheet (B1, Section 8) and of H6's questions.

Usage: python3 check_questions.py [--questions questions.toml] [--counts frozen] [--fixture ../fixture]
                                  [--dev ../../measurement]

It prints the counts, the questions of the development set that look alike, and the problems; it ends with 1 when it
lists a problem.
"""
from __future__ import annotations

import argparse
import collections
import glob
import os
import re
import sys
from dataclasses import dataclass, field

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


def _by(rows, key):
    return dict(collections.Counter(key(q) for q in rows))


@dataclass(frozen=True)
class FeatureCounts:
    """The counts of the frozen file: its questions by hub, language and kind, each held to `exactly` a value, and its
    features, each held to `at_least` a number; every one of `formats` is the format of an attachment source."""

    exactly: dict
    at_least: dict
    formats: tuple

    def of(self, questions, items):
        """The counts of `questions` as printed, by name, and the targets they miss."""
        ans = [q for q in questions if q["covered"]]
        unc = [q for q in questions if not q["covered"]]
        formats = collections.Counter(
            items[q["source"]]["format"] for q in ans if items[q["source"]]["kind"] == "attachment"
        )
        counts = {
            "answerable per hub": _by(ans, lambda q: q["hub"]),
            "answerable in Lithuanian per hub": _by([q for q in ans if q["language"] == "lt"], lambda q: q["hub"]),
            "not covered per hub": _by(unc, lambda q: q["hub"]),
            "not covered in Lithuanian per hub": _by([q for q in unc if q["language"] == "lt"], lambda q: q["hub"]),
            "not covered by kind": _by(unc, lambda q: q["kind"]),
            "attachment sources": sum(formats.values()),
            "attachment formats": dict(formats),
            "table sources": sum("table" in q["features"] for q in ans),
            "superseded": sum("superseded" in q["features"] for q in ans),
            "two key elements or more": sum("two_elements" in q["features"] for q in ans),
            "English questions on Lithuanian content": sum(
                q["language"] == "en" and items[q["source"]]["language"] == "lt" for q in ans
            ),
            "Lithuanian questions on Lithuanian content": sum(
                q["language"] == "lt" and items[q["source"]]["language"] == "lt" for q in ans
            ),
        }
        missed = [f"{name} is {counts[name]}, not {value}" for name, value in self.exactly.items() if counts[name] != value]
        missed += [f"{name} is {counts[name]}, fewer than {least}" for name, least in self.at_least.items() if counts[name] < least]
        missed += [f"no attachment source of the format {f}" for f in self.formats if f not in formats]
        return counts, missed


# The frozen file's counts: the targets of the design sheet (B1, Section 8) and the 13 questions of H6.
FROZEN_SET = FeatureCounts(
    exactly={
        "answerable per hub": {"H1": 14, "H2": 13, "H3": 13, "H6": 9},
        "answerable in Lithuanian per hub": {"H1": 2, "H2": 4, "H3": 2, "H6": 9},
        "not covered per hub": {"H1": 3, "H2": 4, "H3": 3, "H6": 4},
        "not covered in Lithuanian per hub": {"H2": 1, "H3": 1, "H6": 4},
        "not covered by kind": {"near_miss": 10, "absent": 4},
    },
    at_least={
        "attachment sources": 10,
        "table sources": 4,
        "superseded": 5,
        "two key elements or more": 6,
        "English questions on Lithuanian content": 2,
    },
    formats=("pdf", "docx", "xlsx", "pptx", "md"),
)
COUNTS = {"frozen": FROZEN_SET}


@dataclass(frozen=True)
class Checked:
    """What the check found of one question file: its counts by name, the questions of the development set that look
    like one of its own (of `development_questions` read), and the problems."""

    counts: dict
    alike: list
    development_questions: int
    problems: list = field(default_factory=list)


def check(questions, counts, fixture=os.path.join(HERE, "..", "fixture"), dev=os.path.join(HERE, "..", "..", "measurement")):
    """The question file `questions` checked against the fixture in the folder `fixture` and held to `counts`, that
    file's counts; `dev` is the folder of the development set, whose questions must not look like the file's."""
    fx = tomllib.load(open(os.path.join(fixture, "fixture.toml"), "rb"))
    items = {it["id"]: it for it in fx["items"]}
    qs = tomllib.load(open(questions, "rb"))["questions"]
    problems = []

    def version_texts(item):
        out = []
        for v in item["versions"]:
            p = v.get("file") or v.get("source")
            out.append(open(os.path.join(fixture, p), encoding="utf-8").read())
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

    counted, missed = counts.of(qs, items)
    problems += [f"target missed: {name}" for name in missed]

    # questions of the development set that look alike
    dev_q = []
    for p in glob.glob(os.path.join(dev, "**", "*.toml"), recursive=True):
        dev_q += re.findall(r'^question = "(.*)"$', open(p, encoding="utf-8").read(), flags=re.M)
    words = lambda s: set(re.findall(r"\w{4,}", s.lower()))
    similar = []
    for q in qs:
        for d in dev_q:
            w1, w2 = words(q["question"]), words(d)
            if w1 and w2 and len(w1 & w2) / len(w1 | w2) >= 0.4:
                similar.append(f"{q['id']} ~ {d}")
    return Checked(counted, similar, len(dev_q), problems)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--questions", default=os.path.join(HERE, "questions.toml"), help="the question file to check")
    ap.add_argument("--counts", choices=sorted(COUNTS), default="frozen", help="the counts that file is held to")
    ap.add_argument("--fixture", default=os.path.join(HERE, "..", "fixture"))
    ap.add_argument("--dev", default=os.path.join(HERE, "..", "..", "measurement"))
    a = ap.parse_args(argv)
    checked = check(a.questions, COUNTS[a.counts], a.fixture, a.dev)
    for k, v in checked.counts.items():
        print(f"{k}: {v}")
    print(f"development-set questions that look alike: {checked.alike or 'none'} (of {checked.development_questions})")
    print("problems:", len(checked.problems))
    for p in checked.problems:
        print("  ", p)
    return 1 if checked.problems else 0


if __name__ == "__main__":
    sys.exit(main())
