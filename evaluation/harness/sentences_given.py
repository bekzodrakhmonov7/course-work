"""The sentences given, rebuilt (spec, "Sentences-given rebuild"): which sentences of the passages found the answering
model was given, the chosen ones and their neighbours, for every answer of an ask run, with no change to the product.

A question record cannot tell them alone. It keeps the reranking scores of the sentences given and marks each as chosen
or neighbour, but not their texts; and once the answering model was asked, its `found` keeps only the passages that gave
a sentence, so a sentence of a passage found that gave none is in no list of it. So a script given to Python in the API
container, as the candidates script is (candidates.py), asks the assistant's own module of what the answering model is
given (`course_work.services.rag.given`) again for the answer's question, as its asker in its own chat session, with the
installation's search index and reranking model and the numbers of the run: the sentences given, the neighbours to each
side and the passage overlap, as the run folder says the assistant's wiki-wide settings and those of indexing were in
force for it (`numbers_of`; run.toml, kept there by `ask --in-force`), whatever the installation holds since. A run
folder whose settings name no neighbours is of a run made before they were a setting, and is asked with none. Only a run
folder that says nothing of what was in force is rebuilt with the numbers in force in the installation at the rebuild,
which are those of its answers only while unchanged since the run; the file says which of the two it was.
The module searches, cuts, deduplicates, reranks, chooses, adds the neighbours, orders and numbers as it did for the
answer, and the script repeats none of its steps (spec "complex questions", "One place that knows what the answering
model is given", "Candidate 4: more of the documentation for the answering model"). What the module cannot know again,
the cut the prompt's limit made, is taken from the record: the module is told how many sentences survived it, as many as
the record marks (of a record made before sentences had marks, as many as it keeps scores), once the answering model was
asked, and makes the cut again (`Given.within`). The search reads one current index, unchanged since the run; the
rebuild is then checked against the record (`checked`): the record's passages must be those found, in order (all of them
when no answering model was asked, otherwise those that gave a sentence), the scores must be the record's
`reranking_scores` within float tolerance (a relative 1e-3, an absolute 1e-5 near 0: the reranking model's own variation
from one call to the next, `SCORE_TOLERANCE`; those beyond the prompt limit's cut were never given), in the order of the
quote numbers, the marks the record's `given_as` in the same order, the reranking model must be the record's, and every
shown quote must be the sentence of its quote number. A record made before sentences were given with their neighbours
keeps no marks, and none is compared; its scores stand best first, while this wiki's module numbers in the order of
reading even with no neighbours, so such a record matches only the rebuild made by the wiki of its run. A run folder of
before the candidate is therefore not rebuilt again once the candidate is installed: its sentences_given.json would be
written anew, almost every record differing from it, and the quotes suite would leave the middle stage untold. A
mismatch is written beside the rebuild, never hidden; the quotes suite then leaves the stage it would decide untold.

    uv run python -m evaluation.harness sentences-given --folder <ask run folder>

Written into the ask run folder: sentences_given.json, {database_account, rebuilt_at, numbers {sentences_given,
neighbours_each_side, passage_overlap, ...}, numbers_of, answers: {"<id>#<repetition>": {found [{passage_id, text}],
given [{number, text, passage_id, score, given_as}], mismatches}}, errors: {key: message}, records, records_matched,
matched_every_record}. `numbers` are those the module was asked with, as it names them, and `numbers_of` whose they are:
"run", as the run folder says were in force for the run, or "installation", as in force when the rebuild was made; both
null when the module was asked nothing, the run having no question record. `given` is what the answering model was
given, in the order of the quote numbers, each sentence with its quote number and its mark, "chosen" or "neighbour", as
the module gives them: nothing when it was not asked. `records` counts the answers that have a question record,
`records_matched` those of them that were rebuilt with no mismatch, and `matched_every_record` says whether that is all
of them and at least one: a run counts only then.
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

# The field that marks a sentence given as chosen or neighbour: of a record as an answer keeps it, and of a rebuild.
from evaluation.harness.asking import MARKS
from evaluation.harness.passages import key_of

REPOSITORY = Path(__file__).resolve().parents[2]
# The API container's Python, given the script on its standard input; run from the repository's root.
DEFAULT_API_PYTHON = "docker compose --env-file production.env -f compose.production.yaml exec -T api python -"
# How the script's one line of result is told from anything logged before it.
MARK = "SENTENCES-GIVEN "
FILE = "sentences_given.json"
# The neighbours to each side of a run whose folder names none: it was made before they were a setting of the wiki.
NO_NEIGHBOURS = 0
# Whose numbers a rebuild was made with (`numbers_of` in the file): those the run folder says were in force for the
# run, or, of a folder that says nothing of them, those in force in the installation when the rebuild was made.
OF_THE_RUN, OF_THE_INSTALLATION = "run", "installation"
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
from course_work.services.indexing_settings import INDEXING_SETTINGS
from course_work.services.rag.given import Numbers, given_for
from course_work.services.search_index import DoclingExtractor, SearchIndex
from course_work.services.storage import get_storage_service
from course_work.settings_for_tests import settings_for_tests

REQUESTS = json.loads(__REQUESTS__)
NUMBERS = json.loads(__NUMBERS__)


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
        # The numbers of the run, as its folder says the assistant's wiki-wide settings and those of indexing were in
        # force for it; of a run whose folder says nothing of them, those in force now. The module makes its numbers
        # of them as the wiki does for an answer.
        if NUMBERS is None:
            assistant, indexing = await ASSISTANT.get(session), await INDEXING_SETTINGS.get(session)
        else:
            assistant, indexing = NUMBERS["assistant"], NUMBERS["indexing"]
        numbers = Numbers.of(assistant, indexing)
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
        # The sentences given stand in the order of their quote numbers, each with its number and its mark, chosen
        # or neighbour, as the module gives them.
        rebuilt[asked["key"]] = {
            "reranking_model": reranking.name,
            "found": [{"passage_id": str(p.id), "text": p.text} for p in given.found],
            "given": [
                {
                    "number": s.number,
                    "text": s.text,
                    "passage_id": str(s.passage.id),
                    "score": s.score,
                    "given_as": s.given_as,
                }
                for s in given.sentences
            ],
        }
    # The numbers as the module names them, each of them: one a later candidate adds is written with no change here.
    result = {"database_account": account, "numbers": vars(numbers), "rebuilt": rebuilt, "errors": errors}
    print(__MARK__ + json.dumps(result))


asyncio.run(main())
'''


class RebuildFailed(RuntimeError):
    """The script in the API container gave no result."""


def numbers_of(description: dict) -> dict | None:
    """The groups of wiki-wide settings a run's folder's run.toml, `description`, says were in force for it (`ask
    --in-force`), the assistant's and indexing's, each whole and named as the wiki names it: the module makes its
    numbers of them as the wiki does for an answer, so a number a later candidate adds to either group needs no change
    here. A folder whose assistant's settings name no neighbours is of a run made before they were a setting: its
    sentences were given with none. Nothing for a folder that does not say what was in force."""
    in_force = description.get("wiki_wide_settings") or {}
    if "assistant" not in in_force or "indexing" not in in_force:
        return None
    return {
        "assistant": {"neighbours_each_side": NO_NEIGHBOURS} | in_force["assistant"],
        "indexing": in_force["indexing"],
    }


def _whose(asked_with: dict | None, of_the_run: dict | None) -> str | None:
    """Whose numbers the module was asked with: the run's, or the installation's at the rebuild; none if not asked."""
    if asked_with is None:
        return None
    return OF_THE_INSTALLATION if of_the_run is None else OF_THE_RUN


def _surviving(answer: dict) -> int:
    """How many sentences the record of `answer` says were given: as many as it marks, each as chosen or neighbour;
    of a record made before sentences had marks, as many as it keeps scores."""
    marks = answer.get(MARKS)
    return len(marks if marks is not None else answer.get("reranking_scores") or [])


def requests_of(answers: list[dict], identifiers: dict) -> list[dict]:
    """One rebuild for each answer the wiki accepted that has a question record. Where the answering model was asked
    it names `surviving`, how many sentences survived the cut of the prompt's limit, which the record alone tells
    (`_surviving`). Where it was not, no prompt was made and nothing was cut."""
    return [
        {
            "key": key_of(a),
            "question": a["question"],
            "hub_id": identifiers["hubs"][a["hub"]],
            "asker_id": identifiers["accounts"][a["asker"]],
            "session_id": a["session_id"],
        }
        | ({"surviving": _surviving(a)} if a.get("model") is not None else {})
        for a in answers
        if a.get("accepted") and a.get("end")
    ]


def script(requests: list[dict], numbers: dict | None = None) -> str:
    """The Python the API container is given: it rebuilds each of `requests` with the run's `numbers` (`numbers_of`;
    without them, with those in force in the installation) and prints one line, `MARK` and JSON."""
    return (
        _SCRIPT.replace("__REQUESTS__", repr(json.dumps(requests)))
        .replace("__NUMBERS__", repr(json.dumps(numbers)))
        .replace("__MARK__", repr(MARK))
    )


def read_output(output: str) -> dict:
    """The script's result: the database account it ran under, the numbers the module was asked with, each rebuild by
    its key, and the keys that failed."""
    line = next((line for line in output.splitlines() if line.startswith(MARK)), None)
    if line is None:
        raise RebuildFailed(f"no result in the output: {output[-2000:]}")
    return json.loads(line.removeprefix(MARK))


def obtain(requests: list[dict], command: str = DEFAULT_API_PYTHON, numbers: dict | None = None) -> dict:
    """Runs the rebuilds in the API container by `command`, which reads a script on its standard input, with the
    run's `numbers`."""
    if not requests:
        return {"database_account": None, "rebuilt": {}, "errors": {}}
    done = subprocess.run(
        shlex.split(command),
        cwd=REPOSITORY,
        input=script(requests, numbers),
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
    given (none when it was not asked) and the mismatches found. The sentences stand in the order of their quote
    numbers, as the record keeps their scores and, since sentences are given with their neighbours, their marks: the
    rebuild must give as many, each with the record's score within float tolerance and the record's mark, and every
    shown quote must be the sentence of its quote number. A rebuild asked with how many sentences survived the cut of
    the prompt's limit (`requests_of`) arrives cut by the module. Only against a record without marks, made before
    sentences were given with their neighbours and best first, is a longer rebuild shortened here to the record's
    scores, as it was then; such a record matches only a rebuild made by the wiki of its run, whose module gave the
    sentences best first."""
    asked = answer.get("model") is not None
    found = [p["passage_id"] for p in rebuilt["found"]]
    recorded = [p["passage_id"] for p in answer.get("found") or []]
    scores = answer.get("reranking_scores") or []
    marks = answer.get(MARKS)
    within = rebuilt["given"][: len(scores)] if asked and marks is None else rebuilt["given"]
    mismatches = []
    if not (_in_order_within(recorded, found) if asked else recorded == found):
        mismatches.append(f"passages: the record keeps {recorded}, the rebuild found {found}")
    if len(within) != len(scores) or not all(
        math.isclose(g["score"], s, **SCORE_TOLERANCE) for g, s in zip(within, scores)
    ):
        mismatches.append(f"scores: the record keeps {scores}, the rebuild gave {[g['score'] for g in within]}")
    if marks is not None and marks != [g[MARKS] for g in within]:
        mismatches.append(f"marks: the record keeps {marks}, the rebuild gave {[g[MARKS] for g in within]}")
    if answer.get("reranking_model") and answer["reranking_model"] != rebuilt["reranking_model"]:
        mismatches.append(
            f"reranking model: the record names {answer['reranking_model']}, the rebuild {rebuilt['reranking_model']}"
        )
    given = within if asked else []
    # By the quote number the module gave each sentence.
    sentence_of = {g["number"]: g["text"] for g in given}
    for quote in answer.get("references") or []:
        number = quote["number"]
        sentence = sentence_of.get(number)
        if sentence != quote["content"]:
            mismatches.append(f"quote {number}: shown {quote['content']!r}, the rebuild gave {sentence!r}")
    return {"found": rebuilt["found"], "given": given, "mismatches": mismatches}


def rebuild(folder: Path, command: str = DEFAULT_API_PYTHON) -> dict:
    """Rebuilds the sentences given of every answer of the ask run `folder` and writes them, checked, into it."""
    description = tomllib.loads((folder / "run.toml").read_text(encoding="utf-8"))
    identifiers = json.loads((Path(description["load"]) / "identifiers.json").read_text(encoding="utf-8"))
    path = folder / "answers.jsonl"
    answers = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    numbers = numbers_of(description)
    read = obtain(requests_of(answers, identifiers), command, numbers)
    written = {
        "database_account": read["database_account"],
        "rebuilt_at": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}",
        # What the module was asked with, and whose numbers they are: the run's, or the installation's now.
        "numbers": read.get("numbers"),
        "numbers_of": _whose(read.get("numbers"), numbers),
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
