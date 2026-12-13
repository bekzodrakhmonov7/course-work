"""The expected quotes of the answerable questions (spec "complex questions", "Expected-quote builder and check"): for
each key element, the sentences that hold its evidence in the current version of any page or attachment the question
names, one or more, cut exactly as the wiki cuts them. The check passes a key element when at least one of its expected
quotes is such a sentence; an expected quote that is none is noted, and the element is refused when none of its is.

The passages are cut by the wiki's own sentence function, imported (`course_work.services.rag.sentences`), and a
sentence found twice counts once, as the wiki gives it (`course_work.services.rag.given`, `Searched.given`).

The stored passages are read by psql in the database container, as the state check reads them (state_check.py): the
API's account sees a passage only for a question asked in a chat session of its hub, and a loaded installation has
none, so the candidates' and passages' way (a script in the API container under that account) finds nothing here. The
query only reads; nothing in the wiki is changed. The command writes a proposal beside the question file, never into
it: the author merges it and approves it.

    uv run python -m evaluation.harness expected-quotes --load <the load's run folder> --out <a folder>
    uv run python -m evaluation.harness expected-quotes --load <the load's run folder> --check [--in-force <file>]

After a rebuild of the search index that a run started, the passages are cut anew, and the run checks the expected
quotes of its question file before anything is asked: with `--in-force`, the file `settings --out` wrote, the check
tells that file its result (`expected_quotes_checks`, one of each question file checked: when, of which question
file, whether it passed, every key element refused and every expected quote noted). A file checked again replaces its
own result alone, so both sets' files are checked into one file before either is asked. `ask --in-force` keeps the
results in the run folder, and asks nothing while one of them failed.
"""

from __future__ import annotations

import json
import re
import sys
import tomllib
import uuid
from pathlib import Path
from datetime import UTC, datetime
from typing import Callable

from course_work.services.rag.sentences import sentences
from evaluation.harness import in_force
from evaluation.harness.state_check import DEFAULT_PSQL, PsqlFailed, run_psql
from evaluation.questions.check_questions import expected_quote_problems, sources_of

_ITEM = re.compile(r"[A-Z]\d+-\d+")


def normal(text: str) -> str:
    """`text` with its spaces normalised, as quotes are compared."""
    return " ".join(text.split())


def current_sentences(passages: list[str]) -> list[str]:
    """The sentences of `passages` cut as the wiki cuts them, in order, each once (as `given.Searched.given`)."""
    return list(dict.fromkeys(s for passage in passages for s in sentences(passage)))


def _holding(cut: list[str], evidence: str) -> list[str]:
    return [s for s in cut if normal(evidence) in normal(s)]


def _crosses(passages: list[str], evidence: str) -> bool:
    """Whether `evidence` stands in two adjacent sentences of a passage joined, and so in neither alone."""
    for passage in passages:
        cut = sentences(passage)
        if any(normal(evidence) in normal(f"{a} {b}") for a, b in zip(cut, cut[1:])):
            return True
    return False


def propose(passages: list[str], evidence: list[str], elements: int) -> dict:
    """The expected quotes of the `elements` key elements of a question, `passages` being those of the current version
    of every page and attachment it names (their texts in order), each element shown by the `evidence` string of its
    place: every sentence holding it, its spaces normalised and its case kept. An element the evidence cannot settle
    has no expected quote and is marked `needs_attention` with the reason: `evidence_not_found`, `crosses_sentences`
    (only in two adjacent sentences), or `in_several_items` (the evidence is not one string per key element, so which
    string shows which element is the author's to say; the sentences holding each string are given)."""
    cut = current_sentences(passages)
    if len(evidence) != elements:
        held = list(dict.fromkeys(s for e in evidence for s in _holding(cut, e)))
        return {
            "expected_quotes": [[] for _ in range(elements)],
            "needs_attention": [
                {"element": i, "reason": "in_several_items", "evidence": list(evidence), "sentences": held}
                for i in range(elements)
            ],
        }
    expected, attention = [], []
    for element, e in enumerate(evidence):
        expected.append(_holding(cut, e))
        if not expected[-1]:
            reason = "crosses_sentences" if _crosses(passages, e) else "evidence_not_found"
            attention.append({"element": element, "reason": reason, "evidence": [e]})
    return {"expected_quotes": expected, "needs_attention": attention}


class ExpectedQuotesFailed(RuntimeError):
    """The passages could not be read, or the question file names a source the load does not."""


def query(sources: list[str], identifiers: dict) -> str:
    """The query of the stored passages of the current version of each of `sources` (fixture item ids): one JSON
    array, an object per source with its passages' texts in order."""
    rows = []
    for item in sources:
        if not _ITEM.fullmatch(item):
            raise ExpectedQuotesFailed(f"{item!r} is no item id")
        if item not in identifiers["items"]:
            raise ExpectedQuotesFailed(f"{item} is no item of the load")
        loaded = identifiers["items"][item]
        page = str(uuid.UUID(loaded["page_id"]))
        attachment = loaded.get("attachment_id") and str(uuid.UUID(loaded["attachment_id"]))
        rows.append(f"('{item}', '{page}'::uuid, " + (f"'{attachment}'::uuid)" if attachment else "NULL::uuid)"))
    return (
        f"WITH wanted(item, page_id, attachment_id) AS (VALUES {', '.join(rows)}) "
        "SELECT coalesce(json_agg(json_build_object('item', w.item, 'texts', ("
        "SELECT coalesce(json_agg(c.content ORDER BY c.chunk_index, c.id), '[]'::json) FROM page_chunks c WHERE "
        "CASE WHEN w.attachment_id IS NULL "
        "THEN c.source_type = 'page' AND c.page_version_id = "
        "(SELECT p.current_version_id FROM pages p WHERE p.id = w.page_id) "
        "ELSE c.attachment_version_id = "
        "(SELECT a.current_version_id FROM attachments a WHERE a.id = w.attachment_id) END"
        ")) ORDER BY w.item), '[]'::json) FROM wanted w"
    )


def stored_passages(
    sources: list[str], identifiers: dict, psql: str = DEFAULT_PSQL, run: Callable[[str, str], str] = run_psql
) -> dict[str, list[str]]:
    """The texts of the stored passages of the current version of each of `sources`, in order, read by `psql`
    (`run` runs a statement through it)."""
    if not sources:
        return {}
    output = run(query(sources, identifiers), psql)
    try:
        read = json.loads(output)
    except json.JSONDecodeError as failed:
        raise ExpectedQuotesFailed(f"no result in the output of psql: {output[-2000:]}") from failed
    texts = {row["item"]: row["texts"] for row in read}
    return {item: texts.get(item, []) for item in sources}


def _answerable(questions: list[dict]) -> list[dict]:
    return [q for q in questions if q["covered"]]


def _toml(value) -> str:
    if isinstance(value, list):
        return "[" + ", ".join(_toml(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(f"{k} = {_toml(v)}" for k, v in value.items()) + "}"
    return json.dumps(value, ensure_ascii=False)


def _passages_of(question: dict, passages: dict[str, list[str]]) -> list[str]:
    """The stored passages of the current version of every page and attachment `question` names, in the order named."""
    return [text for source in sources_of(question) for text in passages[source]]


def write_proposal(questions: list[dict], passages: dict[str, list[str]], out: Path) -> int:
    """Writes `expected_quotes.toml`, the proposal, and `needs_attention.txt`, the elements left to the author, into
    `out`; the number of elements left. A question's expected quotes come from any page or attachment it names."""
    out.mkdir(parents=True, exist_ok=True)
    blocks, listed = [], []
    for q in _answerable(questions):
        proposed = propose(_passages_of(q, passages), q["evidence"], len(q["key_elements"]))
        marks = [{"element": m["element"], "reason": m["reason"]} for m in proposed["needs_attention"]]
        # The pages and attachments are named as the question file names them: the frozen file's one `source`.
        named = f'source = {_toml(q["source"])}' if "sources" not in q else f'sources = {_toml(sources_of(q))}'
        blocks.append(
            f'[[questions]]\nid = {_toml(q["id"])}\n{named}\n'
            f"expected_quotes = {_toml(proposed['expected_quotes'])}\nneeds_attention = {_toml(marks)}\n"
        )
        for m in proposed["needs_attention"]:
            line = (
                f"{q['id']} ({', '.join(sources_of(q))}) key element {m['element'] + 1} "
                f"{q['key_elements'][m['element']]!r}: {m['reason']}; evidence {m['evidence']!r}"
            )
            if "sentences" in m:
                line += f"; sentences holding it {m['sentences']!r}"
            listed.append(line)
    (out / "expected_quotes.toml").write_text("\n".join(blocks), encoding="utf-8")
    (out / "needs_attention.txt").write_text("".join(f"{line}\n" for line in listed), encoding="utf-8")
    return len(listed)


def check(questions: list[dict], passages: dict[str, list[str]]) -> tuple[list[str], list[str]]:
    """The key elements refused and the expected quotes noted. A key element passes when at least one of its expected
    quotes is a sentence of the current version of one of its question's pages or attachments (spaces normalised); an
    expected quote that is none is noted beside one that is, and the element is refused when none of its is: every
    key element of an answerable question without `expected_quotes` is refused, as one whose list is empty."""
    refused, noted = [], []
    for q in _answerable(questions):
        current = {normal(s) for s in current_sentences(_passages_of(q, passages))}
        where = f"the current version of {' or '.join(sources_of(q))}"
        for n, entry in enumerate(q.get("expected_quotes", [[] for _ in q.get("key_elements", [])])):
            element = f"key element {n + 1} ({q['key_elements'][n]!r})"
            strangers = [quote for quote in entry if normal(quote) not in current]
            if not entry:
                refused.append(f"{q['id']}: {element} has no expected quote")
            elif len(strangers) == len(entry):
                listed = ", ".join(repr(quote) for quote in strangers)
                refused.append(
                    f"{q['id']}: none of the expected quotes of {element} is a sentence of {where}: {listed}"
                )
            else:
                noted += [f"{q['id']}: {quote!r} is no sentence of {where}" for quote in strangers]
    return refused, noted


def run_command(args, run: Callable[[str, str], str] = run_psql) -> int:
    """`expected-quotes`: the proposal for the questions of `args.questions` into `args.out`, or with `args.check` the
    check of their approved expected quotes; `run` runs psql."""
    questions = tomllib.loads(Path(args.questions).read_text(encoding="utf-8"))["questions"]
    if args.check:
        shape = [p for q in questions for p in expected_quote_problems(q)]
        if shape:
            return _checked(args, shape, [])
    identifiers = json.loads((Path(args.load) / "identifiers.json").read_text(encoding="utf-8"))
    sources = sorted({source for q in _answerable(questions) for source in sources_of(q)})
    passages = stored_passages(sources, identifiers, args.psql, run)
    if args.check:
        return _checked(args, *check(questions, passages))
    left = write_proposal(questions, passages, Path(args.out))
    print(f"Proposal: {Path(args.out) / 'expected_quotes.toml'}; {left} key element(s) need attention.")
    return 0


def _checked(args, refused: list[str], noted: list[str]) -> int:
    """Prints what the check found, `refused` and `noted`, and tells it to the file `settings --out` wrote where the
    run names one (`args.in_force`), as the result of the check of this question file; 1 when anything is refused."""
    for note in noted:
        print(f"Noted: {note}")
    # A caller that knows nothing of the file of what is in force names none.
    if file := getattr(args, "in_force", None):
        result = {
            "checked_at": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}",
            "questions": str(Path(args.questions).resolve()),
            "passed": not refused,
            "refused": refused,
            "noted": noted,
        }
        in_force.checked(Path(file), result)
    if refused:
        print("\n".join(refused), file=sys.stderr)
        return 1
    print(
        "Every key element has an expected quote that is a sentence of the current version of what its question names."
    )
    return 0


def add_command(commands, *, evaluation: Path) -> None:
    """The `expected-quotes` command."""
    built = commands.add_parser("expected-quotes", help="propose, or check, the expected quotes of the questions")
    built.add_argument("--load", required=True, help="the run folder of the load: its identifiers.json")
    built.add_argument("--questions", default=str(evaluation / "questions" / "questions.toml"))
    built.add_argument("--out", help="the folder the proposal is written to (needed unless --check)")
    built.add_argument("--check", action="store_true", help="check the approved expected quotes instead")
    built.add_argument("--psql", default=DEFAULT_PSQL, help="the command the query is given to")
    built.add_argument(
        "--in-force",
        help="with --check, the file `settings --out` wrote for a run: it is told the result of the check, for "
        "`ask --in-force`",
    )
    built.set_defaults(command_function=_guarded)


def _guarded(args) -> int:
    if not args.check and not args.out:
        print("Stopped: --out is needed unless --check", file=sys.stderr)
        return 1
    try:
        return run_command(args)
    except (ExpectedQuotesFailed, PsqlFailed, OSError) as refused:
        print(f"Stopped: {refused}", file=sys.stderr)
        return 1
