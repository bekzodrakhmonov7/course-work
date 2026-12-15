"""Checks a question file of the evaluation against the fixture (B2) and against the counts that file is held to.

One check serves both files (spec "complex questions", "Stage 1: the question set"): it is given the file and its
counts. The frozen file's counts are the targets of the design sheet (B1, Section 8) and of H6's questions.

Usage: python3 check_questions.py [--questions questions.toml] [--counts frozen|complex] [--fixture ../fixture]
                                  [--dev ../../measurement]

It prints the counts, the questions of the development set that look alike, and the problems; it ends with 1 when it
lists a problem.

The second file, the complex questions, is in the frozen file's format (the legend at the head of questions.toml),
with these fields beside it:

sources           the pages and attachments of the fixture that hold the answer, one or more item ids, each named
                  once; the frozen file's single `source` is still read. Each is known, in the question's hub and not
                  forbidden
key_elements      any number, at least one; `evidence` holds, one string to each key element, exact text of the
                  current version of any of the sources (an element that needs two sentences is two elements)
category          of an answerable question that is no guarding question, exactly one of: follow_up, other_words,
                  several_parts, several_pages, procedure
guarding_kind     of a guarding question, instead of a category: covered_in_part (answerable, with the key elements
                  of the part the documentation covers), follow_up_not_answered (not covered: `kind` near_miss with
                  its `near_item`, or absent with its `why`, no key elements, no expected quotes), calculation
                  (answerable, with the key elements of the documentation's facts an answer must show). Every
                  question not covered of this file is a follow-up question not answered
forbidden_values  of a question asking for a calculation, at least one: the derived values, as text, an answer must
                  not show. On no other question
session, place    the chat session of the file a question belongs to, by a name, and its place in it, from 1. A
                  question naming neither is a chat session of one question. The questions of one chat session
                  share a hub and an asker, a question naming no `asker` being asked by the account "newcomer"; a
                  follow-up question is never the first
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
LANGUAGES = ("en", "lt")
# The categories of the second file: an answerable question that is no guarding question has exactly one.
CATEGORIES = ("follow_up", "other_words", "several_parts", "several_pages", "procedure")
# The guarding kinds: a question of several parts the documentation covers in part, a follow-up question it does not
# answer, a question asking for a calculation. The first and the last are answerable, the second is not covered.
GUARDING_KINDS = ("covered_in_part", "follow_up_not_answered", "calculation")
# Who asks a question that names no `asker`: the asker of the table `questions`, as the harness asks it
# (evaluation/harness/asking.py, ASKER_OF_TABLE).
DEFAULT_ASKER = "newcomer"
# What a question not covered is, in either file: the hub holds the subject but not the detail asked, or nothing.
KINDS = ("near_miss", "absent")


def sources_of(q):
    """The pages and attachments of the fixture a question names as holding its answer, by their item ids: its
    `sources`, or the single `source` of the frozen file; none for a `sources` that is no list, which the check
    lists."""
    if "sources" in q:
        return list(q["sources"]) if isinstance(q["sources"], list) else []
    return [q["source"]] if "source" in q else []


def _texts(value) -> bool:
    """Whether `value` is a list of text, as key elements and evidence are."""
    return isinstance(value, list) and all(isinstance(text, str) for text in value)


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
    quotes, elements = q["expected_quotes"], len(q.get("key_elements", []))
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


def kind_problems(q, categories):
    """What is wrong with a question's language, category, guarding kind and forbidden values; `categories` says
    whether the file is one whose answerable questions each have a category."""
    problems = []
    if q.get("language") not in LANGUAGES:
        problems.append(f"{q['id']}: language {q.get('language')!r} is neither en nor lt")
    guarding = q.get("guarding_kind")
    if guarding is None:
        if not q["covered"]:
            if categories:
                problems.append(
                    f"{q['id']}: names no guarding kind; a question not covered of this file is a follow-up question "
                    "not answered"
                )
            problems += [f"{q['id']}: category on a question not covered"] if "category" in q else []
        elif categories:
            problems += category_problems(q)
    else:
        if guarding not in GUARDING_KINDS:
            problems.append(f"{q['id']}: unknown guarding kind {guarding!r}; it is one of {', '.join(GUARDING_KINDS)}")
        elif q["covered"] != (guarding != "follow_up_not_answered"):
            what = "an answerable question" if q["covered"] else "a question not covered"
            problems.append(f"{q['id']}: guarding kind {guarding} on {what}")
        if "category" in q:
            problems.append(f"{q['id']}: a guarding question has a guarding kind and no category")
    values = q.get("forbidden_values")
    if guarding == "calculation":
        if not values:
            problems.append(f"{q['id']}: a question asking for a calculation lists no forbidden value")
        elif not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
            problems.append(f"{q['id']}: forbidden_values is not a list of values written as text")
    elif values is not None:
        problems.append(f"{q['id']}: forbidden_values on a question that asks for no calculation")
    return problems


def category_problems(q):
    """What is wrong with the category of an answerable question that is no guarding question: it has exactly one."""
    named = q.get("category", [])
    one_of = f"an answerable question has one of {', '.join(CATEGORIES)}"
    if not isinstance(named, list):
        return [] if named in CATEGORIES else [f"{q['id']}: unknown category {named!r}; {one_of}"]
    if not named:
        return [f"{q['id']}: names no category; {one_of}"]
    if len(named) == 1:
        return [f"{q['id']}: category is a list, not one name"]
    listed = ", ".join(str(name) for name in named)
    return [f"{q['id']}: names {len(named)} categories ({listed}); an answerable question has exactly one"]


def not_covered_problems(q, items):
    """What is wrong with a question not covered, a guarding follow-up question not answered included: it says what it
    is by `kind`, with its `near_item` or its `why`, and has no key elements."""
    problems = []
    kind = q.get("kind")
    if kind not in KINDS:
        problems.append(f"{q['id']}: kind {kind!r} is neither near_miss nor absent")
    elif kind == "near_miss":
        if q.get("near_item") not in items:
            problems.append(f"{q['id']}: unknown near item {q.get('near_item')}")
        elif items[q["near_item"]]["hub"] != q["hub"]:
            problems.append(f"{q['id']}: near item in another hub")
    elif not q.get("why"):
        problems.append(f"{q['id']}: an absent question does not say why no item of the hub answers it")
    if q.get("key_elements"):
        problems.append(f"{q['id']}: key elements on a question not covered")
    return problems


def chat_session_problems(questions):
    """What is wrong with the chat sessions of a file (`session`, a name, and `place`, a number from one; a question
    naming neither is a chat session of one question): the questions of one share a hub and an asker, their places run
    from one without a gap or a repeat, and a follow-up question is not the first of its chat session."""
    problems, sessions = [], collections.defaultdict(list)
    for q in questions:
        if "session" in q and "place" in q:
            sessions[q["session"]].append(q)
        elif "session" in q:
            problems.append(f"{q['id']}: names a chat session without its place in it")
        elif "place" in q:
            problems.append(f"{q['id']}: names a place without its chat session")
        follow_up = q.get("category") == "follow_up" or q.get("guarding_kind") == "follow_up_not_answered"
        if follow_up and ("session" not in q or q.get("place") == 1):
            problems.append(f"{q['id']}: a follow-up question is the first of its chat session")
    for name, asked in sessions.items():
        hubs = sorted({q["hub"] for q in asked})
        if len(hubs) > 1:
            problems.append(f"chat session {name}: questions of several hubs ({', '.join(hubs)})")
        if len({q.get("asker") or DEFAULT_ASKER for q in asked}) > 1:
            problems.append(f"chat session {name}: questions of several askers")
        places = [q["place"] for q in asked]
        if {repr(place) for place in places} != {repr(n + 1) for n in range(len(places))}:
            listed = ", ".join(str(place) for place in places)
            problems.append(f"chat session {name}: places {listed} do not run from one without a gap or a repeat")
    return problems


def _counted(number, what):
    return f"{number} {what}" if number == 1 else f"{number} {what}s"


def _by(rows, key):
    return dict(collections.Counter(key(q) for q in rows))


@dataclass(frozen=True)
class FeatureCounts:
    """The counts of the frozen file: its questions by hub, language and kind, each held to `exactly` a value, and its
    features, each held to `at_least` a number; every one of `formats` is the format of an attachment source. A
    question of the second format is counted by each page and attachment it names."""

    exactly: dict
    at_least: dict
    formats: tuple
    # The frozen file's questions have no category.
    categories = False

    def of(self, questions, items):
        """The counts of `questions` as printed, by name, and the targets they miss."""
        ans = [q for q in questions if q["covered"]]
        unc = [q for q in questions if not q["covered"]]

        def named(q):
            return [items[name] for name in sources_of(q) if isinstance(name, str) and name in items]

        formats = collections.Counter(item["format"] for q in ans for item in named(q) if item["kind"] == "attachment")
        counts = {
            "answerable per hub": _by(ans, lambda q: q["hub"]),
            "answerable in Lithuanian per hub": _by([q for q in ans if q["language"] == "lt"], lambda q: q["hub"]),
            "not covered per hub": _by(unc, lambda q: q["hub"]),
            "not covered in Lithuanian per hub": _by([q for q in unc if q["language"] == "lt"], lambda q: q["hub"]),
            "not covered by kind": _by(unc, lambda q: q.get("kind")),
            "attachment sources": sum(formats.values()),
            "attachment formats": dict(formats),
            "table sources": sum("table" in q.get("features", []) for q in ans),
            "superseded": sum("superseded" in q.get("features", []) for q in ans),
            "two key elements or more": sum("two_elements" in q.get("features", []) for q in ans),
            "English questions on Lithuanian content": sum(
                q["language"] == "en" and any(item["language"] == "lt" for item in named(q)) for q in ans
            ),
            "Lithuanian questions on Lithuanian content": sum(
                q["language"] == "lt" and any(item["language"] == "lt" for item in named(q)) for q in ans
            ),
        }
        missed = [
            f"{name} is {counts[name]}, not {value}" for name, value in self.exactly.items() if counts[name] != value
        ]
        missed += [
            f"{name} is {counts[name]}, fewer than {least}"
            for name, least in self.at_least.items()
            if counts[name] < least
        ]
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


@dataclass(frozen=True)
class CategoryCounts:
    """The counts of the second file, the complex questions: `per_category`, the least and the most answerable
    questions a category may have."""

    per_category: tuple
    # Every answerable question that is no guarding question has a category.
    categories = True

    def of(self, questions, items):
        """The counts of `questions` as printed, by name, and the targets they miss. A guarding question counts in no
        category."""
        counted = [q for q in questions if q["covered"] and "guarding_kind" not in q]
        per = {name: sum(q.get("category") == name for q in counted) for name in CATEGORIES}
        lithuanian = {
            name: sum(q.get("category") == name and q.get("language") == "lt" for q in counted) for name in CATEGORIES
        }
        of, lt = sum(per.values()), sum(lithuanian.values())
        counts = {
            "answerable per category": per,
            "answerable in Lithuanian per category": lithuanian,
            "Lithuanian share of the answerable questions of a category": (
                f"{lt} of {of} ({round(100 * lt / of)}%)" if of else "0 of 0"
            ),
            "guarding questions by guarding kind": {
                kind: sum(q.get("guarding_kind") == kind for q in questions) for kind in GUARDING_KINDS
            },
        }
        least, most = self.per_category
        missed = [
            f"{least} to {most} answerable questions of the category {name}, {n} found"
            for name, n in per.items()
            if not least <= n <= most
        ]
        return counts, missed


# The second file's counts (spec "complex questions", "Stage 1: the question set"): 8 to 10 questions to a category.
COMPLEX_SET = CategoryCounts(per_category=(8, 10))
COUNTS = {"frozen": FROZEN_SET, "complex": COMPLEX_SET}


@dataclass(frozen=True)
class Checked:
    """What the check found of one question file: its counts by name, the questions of the development set that look
    like one of its own (of `development_questions` read), and the problems."""

    counts: dict
    alike: list
    development_questions: int
    problems: list = field(default_factory=list)


FIXTURE = os.path.join(HERE, "..", "fixture")
DEVELOPMENT_SET = os.path.join(HERE, "..", "..", "measurement")


def check(questions, counts, fixture=FIXTURE, dev=DEVELOPMENT_SET):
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
        problems += kind_problems(q, counts.categories)
        if not q["covered"]:
            problems += not_covered_problems(q, items)
            continue
        listed = q.get("sources", [])
        if not isinstance(listed, list) or not all(isinstance(name, str) for name in listed):
            problems.append(f"{q['id']}: sources is not a list of item ids")
            continue
        named = list(dict.fromkeys(sources_of(q)))
        problems += [f"{q['id']}: source {name} is named more than once" for name in named if listed.count(name) > 1]
        if "source" in q and "sources" in q:
            problems.append(f"{q['id']}: names both source and sources")
        if not named:
            problems.append(f"{q['id']}: names no page or attachment")
        problems += [f"{q['id']}: unknown source {name}" for name in named if name not in items]
        if not named or any(name not in items for name in named):
            continue
        for name in named:
            if items[name]["hub"] != q["hub"]:
                problems.append(f"{q['id']}: source {name} is in {items[name]['hub']}, question in {q['hub']}")
            if name in FORBIDDEN or items[name]["hub"] in ("H4", "H5"):
                problems.append(f"{q['id']}: forbidden source {name}")
        elements, evidence = q.get("key_elements", []), q.get("evidence", [])
        unread = [name for name, texts in (("key_elements", elements), ("evidence", evidence)) if not _texts(texts)]
        problems += [f"{q['id']}: {name} is not a list of text" for name in unread]
        if unread:
            continue
        if not elements:
            problems.append(f"{q['id']}: an answerable question has no key element")
        if not evidence:
            problems.append(f"{q['id']}: an answerable question has no evidence")
        elif counts.categories and elements and len(evidence) != len(elements):
            problems.append(
                f"{q['id']}: {_counted(len(evidence), 'evidence string')} for {_counted(len(elements), 'key element')}"
                "; an element that needs two sentences is two elements"
            )
        # The texts of every version of each item named, the current version last.
        texts = [version_texts(items[name]) for name in named]
        of = " or ".join(named)
        for e in evidence:
            if not any(e in versions[-1] for versions in texts):
                problems.append(f"{q['id']}: evidence {e!r} not in the current version of {of}")
        if "features" not in q:
            continue
        if "superseded" in q["features"]:
            if all(len(versions) < 2 for versions in texts):
                problems.append(f"{q['id']}: marked superseded but {of} has one version")
            elif evidence and any(evidence[0] in t for versions in texts for t in versions[:-1]):
                problems.append(f"{q['id']}: the current value {evidence[0]!r} is also in an older version")
        if ("attachment" in q["features"]) != any(items[name]["kind"] == "attachment" for name in named):
            problems.append(f"{q['id']}: feature attachment does not match the source's kind")
        if ("cross_language" in q["features"]) != any(q["language"] != items[name]["language"] for name in named):
            problems.append(f"{q['id']}: feature cross_language does not match the languages")
        if ("two_elements" in q["features"]) != (len(elements) >= 2):
            problems.append(f"{q['id']}: feature two_elements does not match the key elements")

    problems += chat_session_problems(qs)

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
    ap.add_argument("--fixture", default=FIXTURE)
    ap.add_argument("--dev", default=DEVELOPMENT_SET)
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
