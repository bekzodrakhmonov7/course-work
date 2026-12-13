"""The sentences given, rebuilt (spec, "Sentences-given rebuild"): which sentences of the passages found the reranking
model gave the answering model, for every answer of an ask run, with no change to the product.

A question record cannot tell them alone. It keeps the reranking scores of the sentences given, but not their texts;
and once the answering model was asked, its `found` keeps only the passages that gave a sentence, so a sentence of a
passage found that gave none is in no list of it. So a script given to Python in the API container, as the candidates
script is (candidates.py), asks the assistant's own module of what the answering model is given
(`course_work.services.rag.given`) again for the answer's question, as its asker in its own chat session, with the
installation's search index and reranking model and the numbers in force there, the assistant's wiki-wide settings:
the run folder keeps none of them, so they are those of the answer only while unchanged since the run.
The module searches, cuts, deduplicates, reranks and numbers as it did for the answer, and the script repeats none of
its steps (spec "complex questions", "One place that knows what the answering model is given"). What the module
cannot know again, how many sentences survived the cut of the prompt's limit, is taken from the record: as many as it
keeps scores, once the answering model was asked. The search reads one current index, unchanged since
the run; the rebuild is then checked against the record (`checked`): the record's passages must be those found, in
order (all of them when no answering model was asked, otherwise those that gave a sentence), the scores must be the
record's `reranking_scores` within float tolerance (a relative 1e-3, an absolute 1e-5 near 0: the reranking model's
own variation from one call to the next, `SCORE_TOLERANCE`; those beyond the prompt limit's cut were never given), the
reranking model must be the record's, and every shown quote must be the sentence of its quote number. A mismatch is
written beside the rebuild, never hidden; the quotes suite then leaves the stage it would decide untold.

    uv run python -m evaluation.harness sentences-given --folder <ask run folder>

Written into the ask run folder: sentences_given.json, {database_account, rebuilt_at, answers: {"<id>#<repetition>":
{found [{passage_id, text}], given [{text, passage_id, score}], mismatches}}, errors: {key: message}, records,
records_matched, matched_every_record}. `given` is what the answering model was given: nothing when it was not asked.
`records` counts the answers that have a question record, `records_matched` those of them that were rebuilt with no
mismatch, and `matched_every_record` says whether that is all of them and at least one: a run counts only then.
"""

from __future__ import annotations

import json
import math
import shlex
import subprocess
import sys
import tomllib
from datetime import UTC, datetime
from pathlib import Path

from evaluation.harness.passages import key_of

REPOSITORY = Path(__file__).resolve().parents[2]
# The API container's Python, given the script on its standard input; run from the repository's root.
DEFAULT_API_PYTHON = "docker compose --env-file production.env -f compose.production.yaml exec -T api python -"
# How the script's one line of result is told from anything logged before it.
MARK = "SENTENCES-GIVEN "
FILE = "sentences_given.json"
# How far a rebuilt score may stand from the record's and still match: the reranking model on the processor does not
# give a sentence the same score every time, the texts and their order the same (one sentence 0.03579533 or 0.0358066,
# a relative 3e-4, at the baseline run again); so a relative 1e-3, and an absolute 1e-5 for scores near 0. No wider.
# Other sentences or another order are told only through the passages and the shown quotes, not by the scores: the
# record keeps no sentence texts, so a sentence no quote shows may differ unseen.
SCORE_TOLERANCE = {"rel_tol": 1e-3, "abs_tol": 1e-5}

_SCRIPT = r'''
import asyncio
import json
from uuid import UUID

from sqlalchemy import text

from course_work.config import get_settings
from course_work.database import AsyncSessionLocal
from course_work.services.ai.model_giver import ModelGiver
from course_work.services.assistant_settings import ASSISTANT
from course_work.services.rag.given import Numbers, given_for
from course_work.services.search_index import DoclingExtractor, SearchIndex
from course_work.services.storage import get_storage_service
from course_work.settings_for_tests import settings_for_tests

REQUESTS = json.loads(__REQUESTS__)


async def main():
    settings = get_settings()
    # The registry as the database holds it (docs/adr/0027).
    giver = ModelGiver(AsyncSessionLocal, data_keys=settings.required_data_keys())
    await giver.refresh()
    index = SearchIndex(
        session_factory=AsyncSessionLocal,
        extractor=DoclingExtractor(),
        model_giver=giver,
        storage=get_storage_service(),
        settings_for_tests=settings_for_tests(settings),
    )
    async with AsyncSessionLocal() as session:
        account = (await session.execute(text("SELECT current_user"))).scalar()
        # The numbers in force now, as the wiki fills them for an answer: the assistant's wiki-wide settings.
        numbers = Numbers.of(await ASSISTANT.get(session))
    rebuilt, errors = {}, {}
    for asked in REQUESTS:
        try:
            reranking = giver.reranking_model()
            # As the answer asked: the question as it was asked, of its chat session's hub, as its asker. A line of
            # an ask run names no earlier question, and they change nothing yet.
            given = await given_for(
                index,
                reranking.model,
                question=asked["question"],
                earlier_questions=[],
                hub=UUID(asked["hub_id"]),
                asker=UUID(asked["asker_id"]),
                chat_session=UUID(asked["session_id"]),
                numbers=numbers,
                surviving=asked.get("surviving"),
            )
        except Exception as failed:
            errors[asked["key"]] = f"{type(failed).__name__}: {failed}"
            continue
        # The sentences given stand in the order of their quote numbers.
        rebuilt[asked["key"]] = {
            "reranking_model": reranking.name,
            "found": [{"passage_id": str(p.id), "text": p.text} for p in given.found],
            "given": [{"text": s.text, "passage_id": str(s.passage.id), "score": s.score} for s in given.sentences],
        }
    print(__MARK__ + json.dumps({"database_account": account, "rebuilt": rebuilt, "errors": errors}))


asyncio.run(main())
'''


class RebuildFailed(RuntimeError):
    """The script in the API container gave no result."""


def requests_of(answers: list[dict], identifiers: dict) -> list[dict]:
    """One rebuild for each answer the wiki accepted that has a question record. Where the answering model was asked
    it names `surviving`, how many sentences survived the cut of the prompt's limit: as many as the record keeps
    scores. Where it was not, no prompt was made and nothing was cut."""
    return [
        {
            "key": key_of(a),
            "question": a["question"],
            "hub_id": identifiers["hubs"][a["hub"]],
            "asker_id": identifiers["accounts"][a["asker"]],
            "session_id": a["session_id"],
        }
        | ({"surviving": len(a.get("reranking_scores") or [])} if a.get("model") is not None else {})
        for a in answers
        if a.get("accepted") and a.get("end")
    ]


def script(requests: list[dict]) -> str:
    """The Python the API container is given: it rebuilds each of `requests` and prints one line, `MARK` and JSON."""
    return _SCRIPT.replace("__REQUESTS__", repr(json.dumps(requests))).replace("__MARK__", repr(MARK))


def read_output(output: str) -> dict:
    """The script's result: the database account it ran under, each rebuild by its key, and the keys that failed."""
    line = next((line for line in output.splitlines() if line.startswith(MARK)), None)
    if line is None:
        raise RebuildFailed(f"no result in the output: {output[-2000:]}")
    return json.loads(line.removeprefix(MARK))


def obtain(requests: list[dict], command: str = DEFAULT_API_PYTHON) -> dict:
    """Runs the rebuilds in the API container by `command`, which reads a script on its standard input."""
    if not requests:
        return {"database_account": None, "rebuilt": {}, "errors": {}}
    done = subprocess.run(
        shlex.split(command),
        cwd=REPOSITORY,
        input=script(requests),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    if done.returncode != 0:
        raise RebuildFailed(f"`{command}` failed ({done.returncode}): {done.stderr.strip()[-2000:]}")
    return read_output(done.stdout)


def _in_order_within(part: list[str], whole: list[str]) -> bool:
    rest = iter(whole)
    return all(i in rest for i in part)


def checked(answer: dict, rebuilt: dict) -> dict:
    """The rebuild of `answer` checked against its record: the passages found, the sentences the answering model was
    given (none when it was not asked; those within the record's scores otherwise) and the mismatches found. A rebuild
    asked with how many sentences survived the cut of the prompt's limit (`requests_of`) arrives cut by the module;
    the cut to the record's scores made here shortens only one asked without it."""
    asked = answer.get("model") is not None
    found = [p["passage_id"] for p in rebuilt["found"]]
    recorded = [p["passage_id"] for p in answer.get("found") or []]
    scores = answer.get("reranking_scores") or []
    within = rebuilt["given"][: len(scores)] if asked else rebuilt["given"]
    mismatches = []
    if not (_in_order_within(recorded, found) if asked else recorded == found):
        mismatches.append(f"passages: the record keeps {recorded}, the rebuild found {found}")
    if len(within) != len(scores) or not all(
        math.isclose(g["score"], s, **SCORE_TOLERANCE) for g, s in zip(within, scores)
    ):
        mismatches.append(f"scores: the record keeps {scores}, the rebuild gave {[g['score'] for g in within]}")
    if answer.get("reranking_model") and answer["reranking_model"] != rebuilt["reranking_model"]:
        mismatches.append(
            f"reranking model: the record names {answer['reranking_model']}, the rebuild {rebuilt['reranking_model']}"
        )
    given = within if asked else []
    for quote in answer.get("references") or []:
        number = quote["number"]
        sentence = given[number - 1]["text"] if 1 <= number <= len(given) else None
        if sentence != quote["content"]:
            mismatches.append(f"quote {number}: shown {quote['content']!r}, the rebuild gave {sentence!r}")
    return {"found": rebuilt["found"], "given": given, "mismatches": mismatches}


def rebuild(folder: Path, command: str = DEFAULT_API_PYTHON) -> dict:
    """Rebuilds the sentences given of every answer of the ask run `folder` and writes them, checked, into it."""
    description = tomllib.loads((folder / "run.toml").read_text(encoding="utf-8"))
    identifiers = json.loads((Path(description["load"]) / "identifiers.json").read_text(encoding="utf-8"))
    path = folder / "answers.jsonl"
    answers = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    read = obtain(requests_of(answers, identifiers), command)
    written = {
        "database_account": read["database_account"],
        "rebuilt_at": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}",
        "answers": {key_of(a): checked(a, read["rebuilt"][key_of(a)]) for a in answers if key_of(a) in read["rebuilt"]},
        "errors": read["errors"],
    }
    # A run counts only if the rebuild matches every record: every answer that has one was rebuilt, and none differs.
    # A run with no record has none matched.
    records = [request["key"] for request in requests_of(answers, identifiers)]
    matched = [key for key in records if key in written["answers"] and not written["answers"][key]["mismatches"]]
    written |= {
        "records": len(records),
        "records_matched": len(matched),
        "matched_every_record": bool(records) and len(matched) == len(records),
    }
    (folder / FILE).write_text(json.dumps(written, indent=2, ensure_ascii=False), encoding="utf-8")
    return written


def add_command(commands) -> None:
    made = commands.add_parser("sentences-given", help="rebuild the sentences given of every answer of an ask run")
    made.add_argument("--folder", required=True, help="the run folder of `ask`")
    made.add_argument("--api-python", default=DEFAULT_API_PYTHON, help="the command that runs Python in the API container")
    made.set_defaults(command_function=_command)


def _command(args) -> int:
    try:
        written = rebuild(Path(args.folder), args.api_python)
    except (RebuildFailed, OSError, KeyError) as failed:
        print(f"Stopped: {failed}", file=sys.stderr)
        return 1
    mismatched = sum(bool(a["mismatches"]) for a in written["answers"].values())
    every = "every record" if written["matched_every_record"] else "not every record"
    print(
        f"Rebuilt {len(written['answers'])} answers; {mismatched} differ from their record, "
        f"{len(written['errors'])} failed. The rebuild matched {written['records_matched']} of {written['records']} "
        f"records: {every if written['records'] else 'no record to match'}. {Path(args.folder) / FILE}"
    )
    return 0
