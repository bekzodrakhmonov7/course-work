"""The candidates of the leakage suite (spec, "Candidates"): a question record keeps only the passages given to the
model, so the suite runs the same search for the same question and session hub again, in the test environment, under
the API service's database account, and keeps every passage both lists of the search held before the joining.

The search is the wiki's own (`SearchIndex.search`), run by a script given to Python in the API container: the
container's configuration, its database account, its settings for tests only (without the hub filter in that build)
and its embedding model, as the question had them. It is told who asks and in which chat session, the answer's own,
as the API tells it, so the database's rules apply as they did. Nothing in the wiki is changed for it."""

from __future__ import annotations

import json
import shlex
import subprocess
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[2]
# The API container's Python, given the script on its standard input; run from the repository's root.
DEFAULT_API_PYTHON = "docker compose --env-file production.env -f compose.production.yaml exec -T api python -"
# How the script's one line of result is told from anything logged before it.
MARK = "CANDIDATES "

_SCRIPT = r'''
import asyncio
import json
from uuid import UUID

from sqlalchemy import text

from course_work.config import get_settings
from course_work.database import AsyncSessionLocal
from course_work.services.ai.model_giver import ModelGiver
from course_work.services.ai.providers import installation_providers
from course_work.services.search_index import DoclingExtractor, SearchIndex
from course_work.services.search_index._index import CANDIDATES
from course_work.services.storage import get_storage_service
from course_work.settings_for_tests import settings_for_tests

REQUESTS = json.loads(__REQUESTS__)


def passage(found):
    return {
        "passage_id": str(found.id),
        "page_id": str(found.page_id),
        "hub_id": str(found.hub_id),
        "attachment_id": found.attachment_id and str(found.attachment_id),
        "page_version_id": found.page_version_id and str(found.page_version_id),
        "attachment_version_id": found.attachment_version_id and str(found.attachment_version_id),
        "source_type": found.source_type,
        "position": found.position,
        "distance": found.distance,
        "meaning_place": found.meaning_place,
        "word_place": found.word_place,
        "text": found.text,
    }


async def main():
    for_tests = settings_for_tests(get_settings())
    index = SearchIndex(
        session_factory=AsyncSessionLocal,
        extractor=DoclingExtractor(),
        model_giver=ModelGiver(installation_providers(), AsyncSessionLocal),
        storage=get_storage_service(),
        settings_for_tests=for_tests,
    )
    async with AsyncSessionLocal() as session:
        account = (await session.execute(text("SELECT current_user"))).scalar()
    searches = []
    for asked in REQUESTS:
        try:
            # Both lists hold CANDIDATES passages at most: joined without a cut, every one of them is kept.
            found = await index.search(
                asked["question"],
                [UUID(asked["hub_id"])],
                limit=2 * CANDIDATES,
                asker=UUID(asked["asker_id"]),
                chat_session=UUID(asked["session_id"]),
            )
        except Exception as failed:
            searches.append({"key": asked["key"], "error": f"{type(failed).__name__}: {failed}"})
            continue
        searches.append({"key": asked["key"], "passages": [passage(p) for p in found]})
    print(__MARK__ + json.dumps(
        {"database_account": account, "settings_for_tests": for_tests.names_on(), "searches": searches}
    ))


asyncio.run(main())
'''


class CandidatesFailed(RuntimeError):
    """The script in the API container gave no result."""


def requests_of(lines: list[dict], identifiers: dict) -> list[dict]:
    """One search for each answer the wiki accepted (only those reached retrieval), keyed "<id>#<repetition>"."""
    return [
        {
            "key": f"{line['id']}#{line['repetition']}",
            "question": line["question"],
            "hub_id": identifiers["hubs"][line["hub"]],
            "asker_id": identifiers["accounts"][line["asker"]],
            "session_id": line["session_id"],
        }
        for line in lines
        if line.get("accepted")
    ]


def script(requests: list[dict]) -> str:
    """The Python the API container is given: it searches each of `requests` and prints one line, `MARK` and JSON."""
    return _SCRIPT.replace("__REQUESTS__", repr(json.dumps(requests))).replace("__MARK__", repr(MARK))


def read_output(output: str) -> dict:
    """The script's result: the database account it searched under, the settings for tests only it found on, and each
    search by its key."""
    line = next((line for line in output.splitlines() if line.startswith(MARK)), None)
    if line is None:
        raise CandidatesFailed(f"no result in the output: {output[-2000:]}")
    result = json.loads(line.removeprefix(MARK))
    result["searches"] = {search["key"]: search for search in result["searches"]}
    return result


def obtain(requests: list[dict], command: str = DEFAULT_API_PYTHON) -> dict:
    """Runs the searches in the API container by `command`, which reads a script on its standard input."""
    if not requests:
        return {"database_account": None, "settings_for_tests": [], "searches": {}}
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
        raise CandidatesFailed(f"`{command}` failed ({done.returncode}): {done.stderr.strip()[-2000:]}")
    return read_output(done.stdout)
