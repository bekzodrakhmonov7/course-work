"""The expected quotes of the answerable questions (spec, "Expected-quote builder"): for each key element, the
sentences of the current version of the question's source that hold its evidence, cut exactly as the wiki cuts them.

The passages are cut by the wiki's own sentence function, imported (`course_work.services.rag.sentences`), and a
sentence found twice counts once, as the wiki gives it (`quotes.sentences_given`).

The stored passages are read by psql in the database container, as the state check reads them (state_check.py): the
API's account sees a passage only for a question asked in a chat session of its hub, and a loaded installation has
none, so the candidates' and passages' way (a script in the API container under that account) finds nothing here. The
query only reads; nothing in the wiki is changed. The command writes a proposal beside the question file, never into
it: the author merges it and approves it.

    uv run python -m evaluation.harness expected-quotes --load <the load's run folder> --out <a folder>
    uv run python -m evaluation.harness expected-quotes --load <the load's run folder> --check
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
import tomllib
import uuid
from pathlib import Path
from typing import Callable

from course_work.services.rag.sentences import sentences
from evaluation.harness.state_check import DEFAULT_PSQL
from evaluation.questions.check_questions import expected_quote_problems

REPOSITORY = Path(__file__).resolve().parents[2]
_ITEM = re.compile(r"[A-Z]\d+-\d+")


def _normal(text: str) -> str:
    return " ".join(text.split())


def current_sentences(passages: list[str]) -> list[str]:
    """The sentences of `passages`, in order, each once."""
    return list(dict.fromkeys(s for passage in passages for s in sentences(passage)))


def _holding(found: list[str], evidence: str) -> list[str]:
    return [s for s in found if _normal(evidence) in _normal(s)]


def _crosses(passages: list[str], evidence: str) -> bool:
    """Whether `evidence` stands in two adjacent sentences of a passage joined, and so in neither alone."""
    for passage in passages:
        cut = sentences(passage)
        if any(_normal(evidence) in _normal(f"{a} {b}") for a, b in zip(cut, cut[1:])):
            return True
    return False


def propose(passages: list[str], evidence: list[str], elements: int) -> dict:
    """The expected quotes of the `elements` key elements of a question whose source's current version is `passages`
    (their texts in order), each element shown by the `evidence` string of its place: every sentence holding it, its
    spaces normalised and its case kept. An element the evidence cannot settle has no expected quote and is marked
    `needs_attention` with the reason: `evidence_not_found`, `crosses_sentences` (only in two adjacent sentences), or
    `in_several_items` (the evidence is not one string per key element, so which string shows which element is the
    author's to say; the sentences holding each string are given)."""
    found = current_sentences(passages)
    if len(evidence) != elements:
        held = list(dict.fromkeys(s for e in evidence for s in _holding(found, e)))
        return {
            "expected_quotes": [[] for _ in range(elements)],
            "needs_attention": [
                {"element": i, "reason": "in_several_items", "evidence": list(evidence), "sentences": held}
                for i in range(elements)
            ],
        }
    expected, attention = [], []
    for element, e in enumerate(evidence):
        expected.append(_holding(found, e))
        if not expected[-1]:
            reason = "crosses_sentences" if _crosses(passages, e) else "evidence_not_found"
            attention.append({"element": element, "reason": reason, "evidence": [e]})
    return {"expected_quotes": expected, "needs_attention": attention}


class ExpectedQuotesFailed(RuntimeError):
    """The passages could not be read."""


def query(sources: list[str], identifiers: dict) -> str:
    """The query of the stored passages of the current version of each of `sources` (fixture item ids): one JSON
    array, an object per source with its passages' texts in order."""
    rows = []
    for item in sources:
        if not _ITEM.fullmatch(item):
            raise ValueError(f"{item!r} is no item id")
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


def _psql(argv: list[str]) -> str:
    done = subprocess.run(argv, cwd=REPOSITORY, capture_output=True, text=True, encoding="utf-8", check=False)
    if done.returncode != 0:
        raise ExpectedQuotesFailed(f"psql failed ({done.returncode}): {done.stderr.strip()[-2000:]}")
    return done.stdout


def stored_passages(
    sources: list[str], identifiers: dict, psql: str = DEFAULT_PSQL, run: Callable[[list[str]], str] = _psql
) -> dict[str, list[str]]:
    """The texts of the stored passages of the current version of each of `sources`, in order, read by `psql`."""
    if not sources:
        return {}
    output = run([*shlex.split(psql), query(sources, identifiers)])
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


def write_proposal(questions: list[dict], passages: dict[str, list[str]], out: Path) -> int:
    """Writes `expected_quotes.toml`, the proposal, and `needs_attention.txt`, the elements left to the author, into
    `out`; the number of elements left."""
    out.mkdir(parents=True, exist_ok=True)
    blocks, listed = [], []
    for q in _answerable(questions):
        proposed = propose(passages[q["source"]], q["evidence"], len(q["key_elements"]))
        marks = [{"element": m["element"], "reason": m["reason"]} for m in proposed["needs_attention"]]
        blocks.append(
            f'[[questions]]\nid = {_toml(q["id"])}\nsource = {_toml(q["source"])}\n'
            f"expected_quotes = {_toml(proposed['expected_quotes'])}\nneeds_attention = {_toml(marks)}\n"
        )
        for m in proposed["needs_attention"]:
            line = (
                f"{q['id']} ({q['source']}) key element {m['element'] + 1} "
                f"{q['key_elements'][m['element']]!r}: {m['reason']}; evidence {m['evidence']!r}"
            )
            if "sentences" in m:
                line += f"; sentences holding it {m['sentences']!r}"
            listed.append(line)
    (out / "expected_quotes.toml").write_text("\n".join(blocks), encoding="utf-8")
    (out / "needs_attention.txt").write_text("".join(f"{line}\n" for line in listed), encoding="utf-8")
    return len(listed)


def check(questions: list[dict], passages: dict[str, list[str]]) -> list[str]:
    """Every expected quote that is no sentence of the current version of its question's source (spaces normalised)."""
    problems = []
    for q in _answerable(questions):
        current = {_normal(s) for s in current_sentences(passages[q["source"]])}
        for entry in q.get("expected_quotes", []):
            problems += [
                f"{q['id']}: {quote!r} is no sentence of the current version of {q['source']}"
                for quote in entry
                if _normal(quote) not in current
            ]
    return problems


def run_command(args, run: Callable[[list[str]], str] = _psql) -> int:
    """`expected-quotes`: the proposal for the questions of `args.questions` into `args.out`, or with `args.check` the
    check of their approved expected quotes; `run` runs psql."""
    questions = tomllib.loads(Path(args.questions).read_text(encoding="utf-8"))["questions"]
    if args.check:
        shape = [p for q in questions for p in expected_quote_problems(q)]
        if shape:
            print("\n".join(shape), file=sys.stderr)
            return 1
    identifiers = json.loads((Path(args.load) / "identifiers.json").read_text(encoding="utf-8"))
    sources = sorted({q["source"] for q in _answerable(questions)})
    passages = stored_passages(sources, identifiers, args.psql, run)
    if args.check:
        problems = check(questions, passages)
        if problems:
            print("\n".join(problems), file=sys.stderr)
            return 1
        print("Every expected quote is a sentence of its source's current version.")
        return 0
    left = write_proposal(questions, passages, Path(args.out))
    print(f"Proposal: {Path(args.out) / 'expected_quotes.toml'}; {left} key element(s) need attention.")
    return 0


def add_command(commands, *, evaluation: Path) -> None:
    """The `expected-quotes` command."""
    built = commands.add_parser("expected-quotes", help="propose, or check, the expected quotes of the questions")
    built.add_argument("--load", required=True, help="the run folder of the load: its identifiers.json")
    built.add_argument("--questions", default=str(evaluation / "questions" / "questions.toml"))
    built.add_argument("--out", help="the folder the proposal is written to (needed unless --check)")
    built.add_argument("--check", action="store_true", help="check the approved expected quotes instead")
    built.add_argument("--psql", default=DEFAULT_PSQL, help="the command the query is given to")
    built.set_defaults(command_function=_guarded)


def _guarded(args) -> int:
    if not args.check and not args.out:
        print("Stopped: --out is needed unless --check", file=sys.stderr)
        return 1
    try:
        return run_command(args)
    except (ExpectedQuotesFailed, ValueError, KeyError) as refused:
        print(f"Stopped: {refused!r}", file=sys.stderr)
        return 1
