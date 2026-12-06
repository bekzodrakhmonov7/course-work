"""The state check of a load (design sheet B1, Section 6, step 9): a database query, kept with the run, counts the
passages of every version; the load fails if a passage of the deleted page or the archived hub is missing, a passage
of a superseded version exists, or an item lacks passages of its current version.

The query runs as the database's superuser through `psql` in the installation's database container (Section 2.11 of
the thesis allows direct database access for this check): row-level security does not hide any hub's passages from it.
"""

from __future__ import annotations

import shlex
import subprocess
from dataclasses import dataclass
from pathlib import Path

# The command is run here, where the Compose files and production.env are.
REPOSITORY = Path(__file__).resolve().parents[2]

# One row per version that has passages: its kind, the page version or the attachment version, how many.
QUERY = (
    "SELECT source_type, coalesce(page_version_id::text, ''), coalesce(attachment_version_id::text, ''), count(*) "
    "FROM page_chunks GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"
)

# psql in the database container of the installation, run from the repository's root: unaligned, tuples only,
# fields split by "|". The query is added as its last argument.
DEFAULT_PSQL = (
    "docker compose --env-file production.env -f compose.production.yaml exec -T postgres "
    "psql -U postgres -d wiki -X -q -A -t -F | -v ON_ERROR_STOP=1 -c"
)


@dataclass(frozen=True)
class LoadedItem:
    """An item as the load left it: its versions' identifiers by number, the newest being the current one."""

    id: str
    versions: dict[int, str]
    # Why its passages must exist although nobody can be answered from them: "deleted page", "archived hub".
    note: str = ""


def state_problems(items: list[LoadedItem], counts: dict[str, int]) -> list[str]:
    """What is wrong with the state, in words; empty when the load reached the state it needs."""
    problems = []
    for item in items:
        name = f"{item.id} ({item.note})" if item.note else item.id
        current = max(item.versions)
        for number, version_id in sorted(item.versions.items()):
            if number != current and counts.get(version_id, 0):
                problems.append(f"{name}: {counts[version_id]} passage(s) of its superseded version v{number}")
        if not counts.get(item.versions[current], 0):
            problems.append(f"{name}: no passage of its current version v{current}")
    return problems


def passage_counts(output: str) -> dict[str, int]:
    """The passages per version identifier, from the output of `QUERY` as `DEFAULT_PSQL` prints it."""
    counts: dict[str, int] = {}
    for line in output.splitlines():
        if not line.strip():
            continue
        _, page_version, attachment_version, count = line.split("|")
        counts[page_version or attachment_version] = int(count)
    return counts


class PsqlFailed(RuntimeError):
    """psql ended with an error."""


def run_psql(statement: str, psql: str = DEFAULT_PSQL) -> str:
    """Runs `statement` through the command `psql` (the statement added as its last argument) from the repository's
    root; its output."""
    done = subprocess.run(
        [*shlex.split(psql), statement], cwd=REPOSITORY, capture_output=True, text=True, encoding="utf-8", check=False
    )
    if done.returncode != 0:
        raise PsqlFailed(f"`{psql}` failed ({done.returncode}): {done.stderr.strip()[-2000:]}")
    return done.stdout


def query_passages(psql: str = DEFAULT_PSQL) -> tuple[str, dict[str, int]]:
    """Runs `QUERY` through the command `psql`; its raw output, to keep with the run, and the counts."""
    output = run_psql(QUERY, psql)
    return output, passage_counts(output)
