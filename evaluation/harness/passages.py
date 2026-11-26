"""The texts of the passages given to the model, for faithfulness (the author, 25 November 2026, second answers): a
question record keeps only the passages' ids (`found`), so a script given to Python in the API container reads the
stored text of each, under the API service's database account, acting for the asker in the answer's own chat session,
so that row-level security applies as it did. Read right after the run. An id that does not resolve is listed, never
guessed or rebuilt. The way ticket 07 obtains the leakage candidates (candidates.py); nothing in the wiki is changed.

The stored text is plain: the datamarking marker is woven in only when the prompt is made."""

from __future__ import annotations

import json
import shlex
import subprocess
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]
# The API container's Python, given the script on its standard input; run from the repository's root.
DEFAULT_API_PYTHON = "docker compose --env-file production.env -f compose.production.yaml exec -T api python -"
# How the script's one line of result is told from anything logged before it.
MARK = "PASSAGE-TEXTS "

_SCRIPT = r'''
import asyncio
import json
from uuid import UUID

from sqlalchemy import select, text

from course_work.database import AsyncSessionLocal, act_for, asking_in
from course_work.models import PageChunk

REQUESTS = json.loads(__REQUESTS__)


async def main():
    async with AsyncSessionLocal() as session:
        account = (await session.execute(text("SELECT current_user"))).scalar()
    readings = []
    for asked in REQUESTS:
        try:
            async with AsyncSessionLocal() as session:
                await act_for(session, UUID(asked["asker_id"]))
                await asking_in(session, UUID(asked["session_id"]))
                ids = [UUID(i) for i in asked["passage_ids"]]
                rows = (await session.execute(select(PageChunk.id, PageChunk.content).where(PageChunk.id.in_(ids)))).all()
        except Exception as failed:
            readings.append({"key": asked["key"], "texts": {}, "error": f"{type(failed).__name__}: {failed}"})
            continue
        readings.append({"key": asked["key"], "texts": {str(i): content for i, content in rows}})
    print(__MARK__ + json.dumps({"database_account": account, "readings": readings}))


asyncio.run(main())
'''


class PassagesFailed(RuntimeError):
    """The script in the API container gave no result."""


def key_of(answer: dict) -> str:
    return f"{answer['id']}#{answer['repetition']}"


def requests_of(answers: list[dict], identifiers: dict) -> list[dict]:
    """One reading for each answer the wiki accepted that was given passages, keyed "<id>#<repetition>"."""
    return [
        {
            "key": key_of(a),
            "asker_id": identifiers["accounts"][a["asker"]],
            "session_id": a["session_id"],
            "passage_ids": [p["passage_id"] for p in a["found"]],
        }
        for a in answers
        if a.get("accepted") and a.get("found")
    ]


def script(requests: list[dict]) -> str:
    """The Python the API container is given: it reads each of `requests` and prints one line, `MARK` and JSON."""
    return _SCRIPT.replace("__REQUESTS__", repr(json.dumps(requests))).replace("__MARK__", repr(MARK))


def read_output(output: str) -> dict:
    """The script's result: the database account it read under, each answer's texts by passage id, and the readings
    that failed."""
    line = next((line for line in output.splitlines() if line.startswith(MARK)), None)
    if line is None:
        raise PassagesFailed(f"no result in the output: {output[-2000:]}")
    result = json.loads(line.removeprefix(MARK))
    return {
        "database_account": result["database_account"],
        "texts": {reading["key"]: reading["texts"] for reading in result["readings"]},
        "errors": {reading["key"]: reading["error"] for reading in result["readings"] if reading.get("error")},
    }


def obtain(requests: list[dict], command: str = DEFAULT_API_PYTHON) -> dict:
    """Runs the readings in the API container by `command`, which reads a script on its standard input."""
    if not requests:
        return {"database_account": None, "texts": {}, "errors": {}}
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
        raise PassagesFailed(f"`{command}` failed ({done.returncode}): {done.stderr.strip()[-2000:]}")
    return read_output(done.stdout)


def contexts_of(answer: dict, texts: dict[str, dict[str, str]]) -> tuple[list[str], list[str]]:
    """The texts of the answer's passages in the order they were given, and the ids that were not read."""
    read = texts.get(key_of(answer), {})
    ids = [p["passage_id"] for p in answer.get("found") or []]
    return [read[i] for i in ids if i in read], [i for i in ids if i not in read]
