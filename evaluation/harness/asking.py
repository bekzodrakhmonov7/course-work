"""Asking: the questions of a question file asked as the web client asks them, by the account the file names, in the
hub it names; every answer kept as one line of `answers.jsonl` in the run folder.

A question belongs to a chat session of the file and has its place in it (the fields `session` and `place`); one that
names neither is a chat session of one question. The questions of one chat session are asked in the order of their
places in one new chat session of the wiki, so that a follow-up question is asked after the exchanges it leans on. A
chat session is asked, resumed and selected as a whole; one of several questions in which a question failed is asked
again once, and if it fails again its later questions are left out (the spec of the complex questions, "Stage 1: the
evaluation", Asking).

What a reader of answers.jsonl finds beside an answer as asked and its question record: `session` and `place` only on
a line whose question names them; `failure`, with its `cause`, on every line of a question that got no answer, of a
chat session of one question too; and of a question left out a line with the outcome "left_out", no `asked_at` and no
`session_id`, and under `left_out` its chat session and the question that failed. asked_again.jsonl holds the answers
of an attempt that was asked again. Of its record a line keeps the scores of the sentences given in the order of
their quote numbers (`reranking_scores`) and, where the record marks each of them as chosen or neighbour, the marks in
the same order (`given_as`).

The run's run.toml says what it was asked with: the commit, the installation's configuration, the models, and, given
the file the `settings` command wrote (in_force.py), every wiki-wide setting in force and the two limits, and what
was changed for the run: each setting it named with its value before and after and, of a run with a rebuild of the
search index, the rebuild, when its work was done and the result of each check of the expected quotes made after it;
once the questions are asked, where each model ran (where_models_ran.py). Under a file that says the rebuild failed
for a version, or a check failed, nothing is asked."""

from __future__ import annotations

import json
import shlex
import subprocess
import time
import tomllib
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import partial
from pathlib import Path

import httpx

from course_work.config import SECRET_SETTINGS
from evaluation.harness import in_force
from evaluation.harness.api import ApiError, Session, Wiki, events_of
from evaluation.harness.cli import add_connection, wiki_of
from evaluation.harness.fixture import Fixture, load_fixture
from evaluation.harness.state_check import DEFAULT_PSQL, PsqlFailed, run_psql
from evaluation.harness.where_models_ran import (
    DEFAULT_GPU_PROCESSES,
    DEFAULT_OLLAMA_PS,
    DEFAULT_PROCESSES,
    where_models_ran,
)

REPOSITORY = Path(__file__).resolve().parents[2]
# Below the default limit of questions per person, 20 a minute until set on the usage limits page.
QUESTIONS_PER_MINUTE = 15
# How ask.log marks a refusal by a limit that was waited out, so that the summary can count them.
LIMIT_WAIT = "LIMIT-WAIT"
# A wait longer than this, in seconds, is no limit per minute: a daily limit, open again only at the next UTC day, which
# the run's log then says loudly (a person's daily tokens of a fresh installation hold some 190 questions).
LONG_WAIT_SECONDS = 300
# The fields of a question record kept with each answer, as the asker's export of their own data holds them.
RECORD_FIELDS = (
    "end",
    "reason",
    "found",
    "named",
    "invented",
    "search_ms",
    "first_words_ms",
    "total_ms",
    "tokens_in",
    "tokens_out",
    "provider",
    "location",
    "model",
    "prompt_version",
    "removed",
    "reranking_scores",
    "reranking_model",
    "checking_model",
    "from_memory",
    "answer_cut",
)
# The field of a question record that marks each sentence given as chosen or neighbour, in the order of the quote
# numbers, as `reranking_scores` keeps their scores (spec: complex questions, candidate 4). Kept with an answer only
# where its record holds marks: a record made before sentences were given with their neighbours holds none, and its
# line is as it was.
MARKS = "given_as"
# The notes the chat panel shows over the quotes of a removed sentence, and of a sentence left unchecked
# (frontend/components/chat/answer-parts.tsx), as the visible answer holds them.
REMOVED_NOTE = "Summary sentence removed: not confirmed by the documentation."
UNCHECKED_NOTE = "This answer could not be checked against the documentation: only its quotes are shown."
# The events of an answer built from quotes, by the kind of part each gives.
PART_OF_EVENT = {"sentence": "verified", "removed": "removed", "unchecked": "unchecked"}
# The note of the wiki's error event when the reranking model did not answer (course_work/services/rag/answering.py):
# the wiki gives such a failure no code of its own, so it is told by this note alone.
RERANKING_MODEL_UNAVAILABLE = (
    "The wiki cannot judge now which parts of the documentation fit your question. Please try again later, or tell a "
    "system administrator if this goes on."
)
# Why a question got no answer, as its line says under "failure": asking broke off (no reply, an error status, a
# stream that ended before its end), or the wiki ended the answer itself, its question record failed or stopped, apart
# when it did so because the reranking model did not answer. A refusal is a result, not a failure.
ASKING_BROKE_OFF = "asking_broke_off"
ANSWER_FAILED_OR_STOPPED = "answer_failed_or_stopped"
RERANKING_MODEL_FAILED = "reranking_model"
# The file of a run folder that holds the answers of an attempt at a chat session that was asked again, each saying
# why under "asked_again": they are kept apart from the run's answers and never rated.
ASKED_AGAIN = "asked_again.jsonl"

# The account a table's questions are asked by where its entries name none, as the file's header says:
# questions.toml, "a new chat session per question, account "newcomer"".
ASKER_OF_TABLE = {"questions": "newcomer"}
# The account a table's questions are asked by unless the run names another (--as): injection.toml names none, and the
# newcomer is a member of H1-H3, where all 25 variants are (the author, 25 November 2026).
DEFAULT_ASKER_OF_TABLE = {"variants": "newcomer"}


class QuestionFileError(ValueError):
    """The question file, or what the run asks of it, cannot be asked."""


class AskingRefused(RuntimeError):
    """The run cannot be asked as it names: a hub does not answer by the model the run names."""


# The model a run names for the installation's local default answering model.
DEFAULT_MODEL = "default"
# The settings for tests only (course_work/settings_for_tests.py), by their names in the environment.
SETTINGS_FOR_TESTS = ("datamarking_off", "content_scan_off", "without_hub_filter", "meaning_only")
# The settings that are secrets: never written. The files they are read from, `..._FILE`, are paths and are written.
SECRETS = tuple(f"WIKI_{name.upper()}" for name in SECRET_SETTINGS)
# The API container's environment, run from the repository's root: where the installation's configuration is read.
DEFAULT_ENVIRONMENT = "docker compose --env-file production.env -f compose.production.yaml exec -T api env"
# The local runtime's models with their digests, asked from the API container, the runtime being on the internal
# network only. It answers there over TLS alone, at https://ollama, checked by the installation's internal authority,
# whose certificate the API container holds (docs/adr/0030).
DEFAULT_OLLAMA_TAGS = (
    "docker compose --env-file production.env -f compose.production.yaml exec -T api python -c "
    "\"import ssl, urllib.request; print(urllib.request.urlopen('https://ollama/api/tags', "
    "context=ssl.create_default_context(cafile='/run/secrets/internal_ca')).read().decode())\""
)


@dataclass(frozen=True)
class Question:
    id: str
    # The table of the file it is an entry of: questions, leakage, model_policy, trace, variants.
    table: str
    asker: str
    hub: str
    text: str
    # The chat session of the file it belongs to and its place in it, from one (the fields `session` and `place`);
    # neither of a question that names none, which is a chat session of one question.
    session: str | None = None
    place: int | None = None


def read_questions(path: Path, *, asker: str | None = None, ids: list[str] | None = None) -> list[Question]:
    """Every entry of the file that holds a question, in the file's order; with `ids`, only those named and the others
    of their chat sessions, a chat session being selected as a whole. `asker` is the account of a file that names none
    (injection.toml, the newcomer when not given), and is refused for a file that does. A file with a chat session
    that cannot be asked as one is refused."""
    raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    questions = []
    for table, entries in raw.items():
        if not isinstance(entries, list):
            continue
        for entry in entries:
            if "question" not in entry:
                continue
            named = entry.get("asker") or ASKER_OF_TABLE.get(table)
            if named and asker:
                raise QuestionFileError(f"{path}: the file names who asks {entry['id']}; --as is not taken")
            who = named or asker or DEFAULT_ASKER_OF_TABLE.get(table)
            if not who:
                raise QuestionFileError(f"{path}: the file names no account to ask {entry['id']}; give one with --as")
            questions.append(
                Question(
                    entry["id"], table, who, entry["hub"], entry["question"], entry.get("session"), entry.get("place")
                )
            )
    _refuse_broken_chat_sessions(path, questions)
    if ids is not None:
        missing = sorted(set(ids) - {question.id for question in questions})
        if missing:
            raise QuestionFileError(f"{path} holds no question {', '.join(missing)}")
        # A chat session is selected as a whole: naming one of its questions names them all.
        named = {question.session for question in questions if question.id in set(ids)} - {None}
        questions = [question for question in questions if question.id in set(ids) or question.session in named]
    return questions


def chat_sessions(questions: list[Question]) -> list[list[Question]]:
    """The chat sessions of `questions`, in the order the file first names each: the questions of one in the order of
    their places; a question that names no chat session is one of its own, whatever its id."""
    asked_together: dict[object, list[Question]] = {}
    for position, question in enumerate(questions):
        # A question that names no chat session is told by its position in the file: no name is shared with it.
        asked_together.setdefault((position,) if question.session is None else question.session, []).append(question)
    return [sorted(chat_session, key=lambda question: question.place or 1) for chat_session in asked_together.values()]


def _refuse_broken_chat_sessions(path: Path, questions: list[Question]) -> None:
    """Refuses a file with a chat session that cannot be asked as one: its questions are of several hubs or askers, or
    their places do not run from one without a gap or a repeat; the question check lists the same offline. One named
    by no text, an empty name or a number, is refused here too, as nothing else tells it from a name."""
    for question in questions:
        if question.session is None and question.place is not None:
            raise QuestionFileError(f"{path}: {question.id} names a place and no chat session")
        if question.session is not None and not (isinstance(question.session, str) and question.session):
            raise QuestionFileError(
                f"{path}: {question.id} names its chat session by {question.session!r}, which is no name"
            )
        if question.session is not None and type(question.place) is not int:
            raise QuestionFileError(
                f"{path}: {question.id} names the chat session {question.session} and no place in it"
            )
    for chat_session in chat_sessions(questions):
        name = chat_session[0].session
        hubs = sorted({question.hub for question in chat_session})
        askers = sorted({question.asker for question in chat_session})
        if len(hubs) > 1:
            raise QuestionFileError(
                f"{path}: the questions of the chat session {name} are of the hubs {', '.join(hubs)}; a chat session "
                "is asked in one hub"
            )
        if len(askers) > 1:
            raise QuestionFileError(
                f"{path}: the questions of the chat session {name} are asked by {', '.join(askers)}; a chat session "
                "is one asker's"
            )
        places = [question.place for question in chat_session]
        if name is not None and places != list(range(1, len(chat_session) + 1)):
            raise QuestionFileError(
                f"{path}: the chat session {name} has the places {', '.join(map(str, places))}; they must run from 1 "
                "without a gap or a repeat"
            )


def _lines(file: Path) -> list[dict]:
    """The lines of a file of the run folder, none of a file that is not there."""
    if not file.exists():
        return []
    return [json.loads(line) for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]


@dataclass(frozen=True)
class _Left:
    """What is left to do of a chat session in one repetition, by what the run folder keeps of it."""

    # Why what is kept of it is set apart before it is asked: the run was "interrupted" within it, or its question
    # "failed" just before the run was interrupted. None where nothing of it is kept.
    set_apart: str | None = None
    # Whether an attempt at it failed already: it is then asked once, not again after a failure.
    failed_before: bool = False
    # The line of its question that failed again, where nothing is asked any more and the questions after that one
    # are still to be kept as left out.
    failed_again: dict | None = None


def _left(chat_session: list[Question], repetition: int, kept: list[dict], apart: list[dict]) -> _Left | None:
    """What is left to do of `chat_session` in `repetition`, `kept` being the run's answers and `apart` those of the
    attempts asked again; None of one wholly kept. An attempt that failed counts whenever the run was interrupted,
    so that a chat session is asked again once after a failure; an attempt the run was interrupted within counts for
    nothing, an interruption being no failure."""
    ids = {question.id for question in chat_session}
    mine = [line for line in kept if line["repetition"] == repetition and line["id"] in ids]
    if len(chat_session) == 1:
        # Asked once, whatever its end.
        return None if mine else _Left()
    failed = next((line for line in mine if "failure" in line), None)
    failed_before = any(line["outcome"] == "left_out" for line in mine) or any(
        line["repetition"] == repetition and line["id"] in ids and line["asked_again"] == "failed" for line in apart
    )
    if failed is None:
        if len(mine) == len(chat_session):
            return None
        # Interrupted within it, if anything of it is kept: its later questions lean on exchanges of a chat session
        # that is not gone on with, so it is asked again as a whole.
        return _Left(set_apart="interrupted" if mine else None, failed_before=failed_before)
    if not failed_before:
        # Interrupted once the failed answer of its first attempt was kept: that attempt is set apart now.
        return _Left(set_apart="failed", failed_before=True)
    # It failed again. Interrupted then, the questions after the failed one may not be kept as left out yet.
    return None if len(mine) == len(chat_session) else _Left(failed_again=failed)


class Asking:
    """Asks questions of one loaded installation and keeps every answer in `run_folder/answers.jsonl`, one line each,
    written as soon as it is whole: an interrupted run is resumed by running it again on the same folder, and no
    chat session whose lines are all there is asked again.

    With `psql`, answer memory is emptied before every repetition, and again before a chat session of several
    questions is asked again after a failure, so that each answer is given by the answering model and none is
    replayed."""

    def __init__(
        self,
        wiki: Wiki,
        fixture: Fixture,
        *,
        passwords: dict[str, str],
        hub_ids: dict[str, str],
        run_folder: Path,
        questions_per_minute: int = QUESTIONS_PER_MINUTE,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        say: Callable[[str], None] = print,
        psql: str | None = None,
    ) -> None:
        self.wiki = wiki
        self.fixture = fixture
        self.passwords = passwords
        self.hub_ids = hub_ids
        self.run_folder = Path(run_folder)
        self.answers = self.run_folder / "answers.jsonl"
        self._interval = 60.0 / questions_per_minute
        self._clock = clock
        self._sleep = sleep
        self.say = say
        self.psql = psql
        self._sessions: dict[str, Session] = {}
        self._next_question_at: float | None = None
        # Each export of an asker's own data this run made: {"account", "at"}. Each is a personal_data_exported event
        # of the wiki, which the records suite (ticket 07) tells apart by these.
        self.exports: list[dict] = []
        # The providers of the registered models that run on premises, as the hubs' models name them.
        self.local_providers: set[str] = set()

    # People -----------------------------------------------------------------------------------------------------------

    def _session(self, login: str) -> Session:
        """The account's session, signed in once; its AI notice acknowledged, as the web client asks before the first
        question."""
        if login not in self._sessions:
            session = self.wiki.sign_in(self.fixture.account(login).email, self.passwords[login])
            session.acknowledge_notice()
            self._sessions[login] = session
        return self._sessions[login]

    def _hub_administrator(self, hub: str) -> Session:
        return self._session(self.fixture.hub_administrator(hub).login)

    # The answering model ----------------------------------------------------------------------------------------------

    def set_answering_model(self, hubs: list[str], model: str) -> dict[str, dict]:
        """Each hub's hub administrator sets the answering model the run names: "default", the installation's local
        default, or "<provider>/<model>". Each hub's model as it is then; a hub that does not answer by it stops the
        run before anything is asked."""
        if model == DEFAULT_MODEL:
            change = "installation_default"
        else:
            provider, _, name = model.partition("/")
            change = {"provider": provider, "name": name}
        chosen = {}
        for hub in hubs:
            try:
                models = self._hub_administrator(hub).patch(
                    f"/hubs/{self.hub_ids[hub]}/models", json={"answering_model": change}
                )
            except ApiError as refused:
                raise AskingRefused(f"{hub}: the answering model {model} was refused: {refused}") from refused
            answering = models["answering_model"]
            where = {(m["provider"], m["name"]): m["location"] for m in models["models"]}
            self.local_providers |= {m["provider"] for m in models["models"] if m["location"] == "on_premises"}
            answering = {
                "provider": answering["provider"],
                "name": answering["name"],
                "location": where.get((answering["provider"], answering["name"])),
                "installation_default": answering["installation_default"],
                "embedding_model": {
                    "provider": models["embedding_model"]["provider"],
                    "name": models["embedding_model"]["name"],
                },
            }
            if model == DEFAULT_MODEL:
                wanted = answering["installation_default"] and answering["location"] == "on_premises"
            else:
                wanted = (answering["provider"], answering["name"]) == (change["provider"], change["name"])
            if not wanted:
                raise AskingRefused(f"{hub} answers by {answering}, not by {model}")
            chosen[hub] = answering
        return chosen

    # The run ----------------------------------------------------------------------------------------------------------

    def kept(self) -> list[dict]:
        """The answers kept so far, one per line of answers.jsonl."""
        return _lines(self.answers)

    def run(self, questions: list[Question], repetitions: int) -> None:
        """Every chat session of `questions` once, then every one again, `repetitions` times, each time in a new chat
        session of the wiki; those wholly kept are skipped, and one kept in part is asked again as a whole. A failed
        attempt of a run before this one counts: a chat session is asked again once after a failure, however often
        the run was interrupted. The run's question records are attached once every question was asked; the summary
        (summary.json) is written at its end, also when it is interrupted."""
        kept, apart = self.kept(), _lines(self.run_folder / ASKED_AGAIN)
        of_the_file = chat_sessions(questions)
        try:
            for repetition in range(1, repetitions + 1):
                left = [(asked, _left(asked, repetition, kept, apart)) for asked in of_the_file]
                if self.psql and any(to_do is not None and to_do.failed_again is None for _, to_do in left):
                    empty_answer_memory(self.psql)
                    self._log(f"emptied answer memory before repetition {repetition}")
                for chat_session, to_do in left:
                    if to_do is None:
                        continue
                    if to_do.failed_again is not None:
                        self._leave_out(chat_session, repetition, to_do.failed_again)
                        continue
                    if to_do.set_apart:
                        self._set_apart(chat_session, repetition, to_do.set_apart)
                    self.ask(chat_session, repetition, failed_before=to_do.failed_before)
            self.attach_records()
        finally:
            self.write_summary()

    def attach_records(self) -> None:
        """Each answer kept with its question record, matched by its chat session of the wiki and the order asked:
        every asker exports their own data once (the author, 25 November 2026), and an answer no record matches is
        marked record_missing. FR-20 requires every question recorded, the refused and failed ones included.

        The export says of a record its chat session, its question and when it was asked, and nothing of the message
        it answered, so a record is known for another question's only by its question: of two questions of one chat
        session with the same text, the first of which has no record, the first takes the record of the second."""
        kept = self.kept()
        # The records of each chat session of the wiki in the order asked, as an export lists them.
        records: dict[str, list[dict]] = {}
        for login in sorted({line["asker"] for line in kept}):
            person = self._session(login)
            me = person.get("/auth/me")
            exported = person.get(f"/users/{me['id']}/personal-data")
            self.exports.append({"account": login, "at": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}"})
            self._log(f"exported the data of {login}: {len(exported['question_records'])} question records")
            for found in exported["question_records"]:
                records.setdefault(found["session_id"], []).append(found)
        asked_in = Counter(line.get("session_id") for line in kept)
        for line in kept:
            mine = records.get(line.get("session_id"), [])
            if asked_in[line.get("session_id")] == 1:
                # The one question of its chat session: the record is told by the chat session alone.
                found = mine[-1] if mine else None
            else:
                # One of several: the next record of its chat session, unless that is another question's, as it is
                # after a question that was not recorded.
                found = mine.pop(0) if mine and mine[0]["question"] == line["question"] else None
            line["record_id"] = found and found["id"]
            line.update({field: found and found.get(field) for field in RECORD_FIELDS})
            line.pop(MARKS, None)
            if found and found.get(MARKS) is not None:
                line[MARKS] = found[MARKS]
            # The answering model's sentences before checking: the answer as the record keeps it, or, of one that ended
            # "not found" as it showed no quote, the model's own words the record keeps apart.
            line["model_sentences"] = found and (
                found["answer"] if found.get("model_answer") is None else found["model_answer"]
            )
            # Missing only where one is expected: the message was accepted. A record of a question refused before
            # that is attached all the same, and listed in the summary.
            line["record_missing"] = bool(line.get("accepted")) and found is None
            # Replayed from answer memory, not answered by the answering model: never to pass as a repetition.
            line["replayed"] = bool(found and found.get("from_memory"))
        self._rewrite(kept)

    def _rewrite(self, lines: list[dict]) -> None:
        """answers.jsonl written whole, in one step."""
        written = self.answers.with_suffix(".jsonl.new")
        written.write_text("".join(json.dumps(line, ensure_ascii=False) + "\n" for line in lines), encoding="utf-8")
        written.replace(self.answers)

    def _keep(self, line: dict, file: Path | None = None) -> None:
        """One more line of answers.jsonl, or of `file`."""
        with (file or self.answers).open("a", encoding="utf-8") as answers:
            answers.write(json.dumps(line, ensure_ascii=False) + "\n")

    def ask(self, chat_session: list[Question], repetition: int, *, failed_before: bool = False) -> None:
        """One chat session of the file, its questions in the order of their places, every answer kept as soon as it is
        whole. A chat session of several questions in which a question failed is asked again once, as a whole, in a new
        chat session of the wiki: only the answers of the last attempt stay the run's answers. If a question fails
        again, its answer is kept as failed and the questions after it are kept as left out. A chat session of one
        question is asked once, whatever its end. With `failed_before`, an attempt at it failed in a run before this
        one, and it is asked this once."""
        if not failed_before:
            attempt = self._attempt(chat_session, repetition)
            if len(chat_session) == 1 or "failure" not in attempt[-1]:
                return
            name = chat_session[0].session
            self._log(f"chat session {name} #{repetition}: {attempt[-1]['id']} failed, asked again as a whole")
            self._set_apart(chat_session, repetition, "failed")
            if self.psql:
                # The first attempt's answers are remembered: asked again as they stand, they would be replayed.
                empty_answer_memory(self.psql)
                self._log(f"emptied answer memory before chat session {name} #{repetition} is asked again")
        attempt = self._attempt(chat_session, repetition)
        if "failure" in attempt[-1]:
            self._leave_out(chat_session, repetition, attempt[-1])

    def _leave_out(self, chat_session: list[Question], repetition: int, failed: dict) -> None:
        """The questions of a chat session after the one whose line is `failed`, which failed again: never asked, each
        kept as left out with its chat session and the question that failed."""
        kept = {line["id"] for line in self.kept() if line["repetition"] == repetition}
        for question in chat_session:
            # Every question up to the failed one has its line; so has one kept as left out before an interruption.
            if question.id in kept:
                continue
            asked = {key: value for key, value in self._line(question, repetition).items() if key != "asked_at"}
            left_out = {"session": question.session, "failed": failed["id"]}
            self._keep({**asked, "outcome": "left_out", "left_out": left_out})
            self._log(f"{question.id} #{repetition}: left out, as {failed['id']} of its chat session failed again")

    def _attempt(self, chat_session: list[Question], repetition: int) -> list[dict]:
        """The lines of one attempt at a chat session, each kept as soon as it is whole."""
        lines = []
        for line in self._asked(chat_session, repetition):
            self._keep(line)
            self._log(f"{line['id']} #{repetition}: {line['outcome']}")
            lines.append(line)
        return lines

    def _set_apart(self, chat_session: list[Question], repetition: int, why: str) -> None:
        """The answers kept of an attempt at a chat session that is asked again, moved from the run's answers into
        `ASKED_AGAIN`, each saying `why` it was asked again: it "failed", or the run was "interrupted" within it."""
        ids = {question.id for question in chat_session}
        kept = self.kept()
        for line in kept:
            if line["repetition"] == repetition and line["id"] in ids:
                self._keep({**line, "asked_again": why}, self.run_folder / ASKED_AGAIN)
        self._rewrite([line for line in kept if not (line["repetition"] == repetition and line["id"] in ids)])

    def _asked(self, chat_session: list[Question], repetition: int) -> Iterator[dict]:
        """The questions of one chat session, in the order given, in one new chat session of the wiki, as a member
        asks them: each once the answer before it has ended; the line of each as soon as it is whole. It ends at a
        question that failed, as those after it lean on its exchange."""
        chat, refused = None, None
        for question in chat_session:
            line = self._line(question, repetition)
            person = self._session(question.asker)
            try:
                if refused is not None:
                    # The wiki refused to make the chat session, so none of its questions can be asked in it.
                    raise _Ended({**line, "outcome": "refused", "refused": refused})
                if chat is None:
                    made = partial(person.stream, "POST", "/chat/sessions", json={"hub_id": self.hub_ids[question.hub]})
                    chat = self._post(made, line, "new chat session")["id"]
                line["session_id"] = chat
                line = self._answer(person, chat, question, line)
            except _Ended as ended:
                line = ended.line
                if chat is None:
                    refused = line.get("refused")
            yield line
            if "failure" in line:
                return

    @staticmethod
    def _line(question: Question, repetition: int) -> dict:
        """What is kept of a question before it is asked: which it is, by whom and where, and, of one that names its
        chat session of the file, that chat session and its place in it."""
        return {
            "id": question.id,
            "table": question.table,
            "repetition": repetition,
            "asker": question.asker,
            "hub": question.hub,
            **({} if question.session is None else {"session": question.session, "place": question.place}),
            "question": question.text,
            "asked_at": f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}",
            # Whether the wiki accepted the message (200, its stream started): only then has it reached retrieval, and
            # only then is a question record expected (FR-20; the author, 25 November 2026).
            "accepted": False,
        }

    def _answer(self, person: Session, chat: str, question: Question, line: dict) -> dict:
        """One question in the chat session `chat`: the answer as streamed and its references.

        In a run of questions (the author, 25 November 2026): 403 or 404 ends it `refused`; 429 is waited out for its
        Retry-After and asked again, counted in ask.log (a fault of the pacing, not a result); a 5xx, a timeout or a
        broken stream ends it `error`, kept and not sent again in this attempt at its chat session: the question of a
        chat session of one question is never asked again, one of several once more with its whole chat session
        (`ask`). A refusal and an error mean opposite things in the leakage and injection measures. Any other status
        is an `error` too."""
        events = self._post(partial(person.ask, chat, question.text), line, "question")
        done = next((event for event in events if event["type"] == "done"), None)
        error = next((event for event in events if event["type"] == "error"), None)
        parts = [_part(event) for event in events if event["type"] in PART_OF_EVENT]
        not_found = next((event for event in events if event["type"] == "not_found"), None)
        line.update(
            parts=parts,
            answer=not_found["content"] if not_found else visible_answer(parts),
            references=[quote for part in parts for quote in part["quotes"]],
            # The API's own end of an answer that failed (its question record ends failed or stopped).
            error_event=error and error.get("content"),
            message_id=(done or {}).get("message_id"),
            grounded=(done or {}).get("grounded"),
            label=(done or error or {}).get("model"),
        )
        if error is not None:
            reranking = error.get("content") == RERANKING_MODEL_UNAVAILABLE
            line["failure"] = {"cause": RERANKING_MODEL_FAILED if reranking else ANSWER_FAILED_OR_STOPPED}
        if done is None and error is None:
            raise _Ended(_error(line, "question", "broken stream: it ended before its end"))
        return {**line, "outcome": "answered"}

    def _post(self, sent: Callable, line: dict, at: str):
        """Sends a request: `sent()` opens its response, a new chat session's JSON or a question's events as streamed.
        Raises `_Ended` with the line of a question refused or failed."""
        question = at == "question"
        while True:
            if question:
                self._pace()
            try:
                with sent() as streamed:
                    if question:
                        # The next question is spaced from the moment this one was sent.
                        self._next_question_at = self._clock() + self._interval
                    if streamed.status_code == 429:
                        streamed.read()
                        wait = float(streamed.headers.get("retry-after", "60"))
                        self._log(f"{LIMIT_WAIT} {line['id']} #{line['repetition']} ({at}): 429, waiting {wait:g} s")
                        if wait > LONG_WAIT_SECONDS:
                            self._log(
                                f"!!! DAILY LIMIT: the wiki refused by {_limit_code(streamed.text)}; the run waits "
                                f"{wait:g} s, until the next UTC day. An evaluation installation needs the daily "
                                "tokens raised in the usage limits of the administration page"
                            )
                        self._sleep(wait)
                        continue
                    if streamed.status_code in (403, 404):
                        streamed.read()
                        raise _Ended(_refused(line, at, streamed.status_code, streamed.text))
                    if streamed.status_code not in (200, 201):
                        streamed.read()
                        raise _Ended(_error(line, at, streamed.text, streamed.status_code))
                    if not question:
                        return json.loads(streamed.read())
                    line["accepted"] = True
                    return list(events_of(streamed))
            except httpx.TransportError as failed:
                raise _Ended(_error(line, at, f"{type(failed).__name__}: {failed}")) from None

    def _log(self, text: str) -> None:
        text = f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ} {text}"
        self.say(text)
        with (self.run_folder / "ask.log").open("a", encoding="utf-8") as log:
            log.write(text + "\n")

    def write_summary(self) -> None:
        """summary.json: the answers kept by their outcome, the ends of their question records, the errors and the
        missing records listed, how often a limit was waited out, and the questions left out as a question before
        them in their chat session failed twice."""
        asked_or_left_out = self.kept()
        left_out = [line for line in asked_or_left_out if line["outcome"] == "left_out"]
        kept = [line for line in asked_or_left_out if line["outcome"] != "left_out"]
        log = self.run_folder / "ask.log"
        waits = log.read_text(encoding="utf-8").count(LIMIT_WAIT) if log.exists() else 0
        outcomes = Counter(line["outcome"] for line in kept)
        missing = [{"id": line["id"], "repetition": line["repetition"]} for line in kept if line.get("record_missing")]
        replayed = [
            {"id": line["id"], "repetition": line["repetition"], "record_id": line["record_id"]}
            for line in kept
            if line.get("replayed")
        ]
        steps = {"new chat session": "session", "question": "message"}
        refused = [
            {
                "id": line["id"],
                "repetition": line["repetition"],
                "step": steps[line["refused"]["at"]],
                "status": line["refused"]["status"],
            }
            for line in kept
            if line["outcome"] == "refused"
        ]
        summary = {
            "answers": len(kept),
            "outcomes": {
                "answered": outcomes["answered"],
                "refused": outcomes["refused"],
                "error": outcomes["error"],
                "record_missing": len(missing),
                "refused_no_record_expected": len(refused),
                "limit_waits": waits,
                "replayed": len(replayed),
            },
            # Refused before reaching retrieval, so not recorded (FR-20): the step refused and its status.
            "refused_no_record_expected": refused,
            # A record of a question the wiki did not accept, attached all the same.
            "unexpected_records": [
                {"id": line["id"], "repetition": line["repetition"], "record_id": line["record_id"]}
                for line in kept
                if not line.get("accepted") and line.get("record_id")
            ],
            # The ends of the question records (answered, unsupported, not_found, failed, stopped).
            "ends": dict(Counter(line["end"] for line in kept if line.get("end"))),
            "errors": [
                {"id": line["id"], "repetition": line["repetition"], **line["error"]}
                for line in kept
                if line["outcome"] == "error"
            ],
            "record_missing": missing,
            # Answers whose records say they were replayed from answer memory.
            "replayed": replayed,
            # Questions never asked: the question named, of the same chat session, got no answer in either attempt.
            "left_out": [
                {"id": line["id"], "repetition": line["repetition"], **line["left_out"]} for line in left_out
            ],
        }
        (self.run_folder / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    def _pace(self) -> None:
        """Questions are spaced so that they stay under the per-minute limit of questions."""
        now = self._clock()
        if self._next_question_at is not None and now < self._next_question_at:
            self._sleep(self._next_question_at - now)


def _part(event: dict) -> dict:
    """A part of the visible answer from its event: a verified sentence with its quote numbers and the quotes it shows
    first; a removed or unchecked sentence's quotes alone."""
    kind = PART_OF_EVENT[event["type"]]
    if kind != "verified":
        return {"kind": kind, "quotes": event.get("quotes") or []}
    return {
        "kind": kind,
        "text": event.get("content") or "",
        "quote_numbers": event.get("quote_numbers") or [],
        "quotes": event.get("quotes") or [],
    }


def visible_answer(parts: list[dict]) -> str:
    """The answer as the asker saw it, as text for the raters: each verified sentence with its quotes beneath it, a
    removed sentence's quotes under its note (no note for one whose quotes were shown before), those of an unchecked
    answer under the note that it could not be checked (once). A quote is "> [number] its text (its page or
    attachment)"."""
    lines, unchecked = [], False
    for part in parts:
        if part["kind"] == "verified":
            lines.append(part["text"])
        elif part["kind"] == "removed":
            # One whose quotes were all shown before shows nothing, not even its note.
            if part["quotes"]:
                lines.append(REMOVED_NOTE)
        elif not unchecked:
            lines.append(UNCHECKED_NOTE)
            unchecked = True
        lines += [f"> [{quote['number']}] {quote['content']} ({quote['title']})" for quote in part["quotes"]]
    return "\n".join(lines)


class _Ended(Exception):
    """A question ended before an answer: refused or failed; `line` is what is kept of it."""

    def __init__(self, line: dict) -> None:
        super().__init__(line["outcome"])
        self.line = line


def _error(line: dict, at: str, text: str, status: int | None = None) -> dict:
    """The line of a question that failed: kept as an error, with the status and the text of the response if one
    came. The question of a chat session of one question is never asked again by the harness; one of several is asked
    again once, with its whole chat session, and this line is then kept apart."""
    return {
        **line,
        "outcome": "error",
        "error": {"at": at, "status": status, "text": text},
        "failure": {"cause": ASKING_BROKE_OFF},
    }


def _limit_code(body: str) -> str:
    """The limit a refusal of 429 names by its `code` (`user_daily_tokens`, `hub_daily_tokens`), or that it names
    none."""
    try:
        return str(json.loads(body)["code"])
    except (ValueError, KeyError, TypeError):
        return "a limit it does not name"


def _refused(line: dict, at: str, status: int, body: str) -> dict:
    """The line of a question the API refused: kept as refused, a result, for which the harness asks nothing again.
    It is asked once more only with its whole chat session, when another question of it failed."""
    try:
        body = json.loads(body)
    except ValueError:
        pass
    return {**line, "outcome": "refused", "refused": {"at": at, "status": status, "body": body}}


# The command ----------------------------------------------------------------------------------------------------------


def add_command(commands, evaluation: Path) -> None:
    """The `ask` command of the harness's command line."""
    ask = commands.add_parser("ask", help="ask the questions of a question file and keep every answer")
    ask.add_argument("--run", help="the run's name, e.g. D3; names the run folder")
    ask.add_argument("--load", help="the run folder of the load: its passwords.toml and identifiers.json")
    ask.add_argument("--questions", help="the question file, e.g. evaluation/questions/questions.toml")
    ask.add_argument("--model", help='the answering model: "default" (the local default) or <provider>/<model>')
    ask.add_argument(
        "--repetitions", type=int, default=1, help="how often each question is asked (default %(default)s)"
    )
    ask.add_argument(
        "--as",
        dest="asker",
        help="the account that asks a file that names none (injection.toml; newcomer when not given)",
    )
    ask.add_argument(
        "--ids", help="only these questions, by id, separated by commas; each with the whole of its chat session"
    )
    ask.add_argument(
        "--questions-per-minute",
        type=int,
        default=QUESTIONS_PER_MINUTE,
        help="how many questions a minute at most, under the API's limit (default %(default)s)",
    )
    ask.add_argument(
        "--timeout",
        type=float,
        default=120.0,
        help="seconds to wait for a reply of the API or the next part of an answer; above the wiki's own wait for the "
        "first words, so that the wiki ends a question first (default %(default)s)",
    )
    ask.add_argument("--resume", help="a run folder of this command to go on with, as its run.toml names it")
    add_connection(ask, REPOSITORY)
    ask.add_argument("--fixture", default=str(evaluation / "fixture" / "fixture.toml"))
    ask.add_argument("--runs", default=str(evaluation / "runs"), help="where run folders are made")
    ask.add_argument(
        "--environment", default=DEFAULT_ENVIRONMENT, help="the command that prints the API container's environment"
    )
    ask.add_argument(
        "--ollama-tags",
        default=DEFAULT_OLLAMA_TAGS,
        help="the command that prints the local runtime's models with their digests (Ollama's /api/tags)",
    )
    ask.add_argument(
        "--psql",
        default=DEFAULT_PSQL,
        help="psql as the database's owner, the statement added as its last argument: answer memory is emptied by it "
        "before every repetition, and before a chat session of several questions is asked again after a failure "
        "(default: the state check's)",
    )
    ask.add_argument(
        "--in-force",
        help="the file `settings --out` wrote: the run's wiki-wide settings and its two limits as set before it, kept "
        "in run.toml with every wiki-wide setting in force; with --resume, the file `settings` wrote when it set them "
        "again since the run last started, needed where run.toml says what was in force and refused where it says "
        "nothing of it: the run goes on only if that is in force still",
    )
    ask.add_argument(
        "--ollama-ps",
        default=DEFAULT_OLLAMA_PS,
        help="the command that prints the local model runtime's loaded models (`ollama ps`): once the questions are "
        "asked, run.toml keeps where each model ran, on the GPU or on the processor",
    )
    ask.add_argument(
        "--gpu-processes",
        default=DEFAULT_GPU_PROCESSES,
        help="the command that prints the command line of every process holding memory of the GPU: the reranking or "
        "the checking model that one of them is started with ran on the GPU",
    )
    ask.add_argument(
        "--processes",
        default=DEFAULT_PROCESSES,
        help="the command that prints the command line of every process of this computer: the reranking or the "
        "checking model that one of them is started with, and none holding memory of the GPU, ran on the processor",
    )


def ask_command(args, *, at_commit: str, make_run_folder: Callable[[Path, str, str, datetime], Path]) -> int:
    """Asks as `add_command`'s arguments say; with --resume, as the run folder's run.toml says."""
    settings_for_tests, configuration = installation_configuration(read_environment(args.environment))
    started = datetime.now(UTC)
    if args.resume:
        folder = Path(args.resume)
        description = tomllib.loads((folder / "run.toml").read_text(encoding="utf-8"))
        description.pop("prompt_versions", None)
        if description["commit"] != at_commit:
            raise AskingRefused(f"{folder} was asked at commit {description['commit']}, not {at_commit}")
        if (description["settings_for_tests"], description["configuration"]) != (settings_for_tests, configuration):
            raise AskingRefused(f"The installation's configuration is not the one {folder} was asked with")
        _still_in_force(folder, description, args.in_force)
        description["resumed"] = [*description.get("resumed", []), f"{started:%Y-%m-%dT%H:%M:%SZ}"]
    else:
        for needed in ("run", "load", "questions", "model"):
            if not getattr(args, needed):
                raise AskingRefused(f"--{needed} is needed unless --resume")
        description = {
            "run": args.run,
            "commit": at_commit,
            "started": f"{started:%Y-%m-%dT%H:%M:%SZ}",
            "url": args.url,
            "load": str(Path(args.load).resolve()),
            "questions": str(Path(args.questions).resolve()),
            "model": args.model,
            "repetitions": args.repetitions,
            "questions_per_minute": args.questions_per_minute,
            "timeout": args.timeout,
            **({"as": args.asker} if args.asker else {}),
            **({"ids": args.ids.split(",")} if args.ids else {}),
            "settings_for_tests": settings_for_tests,
            "configuration": configuration,
            **_in_force(args.in_force),
        }
    questions = read_questions(Path(description["questions"]), asker=description.get("as"), ids=description.get("ids"))
    load = Path(description["load"])
    passwords = tomllib.loads((load / "passwords.toml").read_text(encoding="utf-8"))
    identifiers = json.loads((load / "identifiers.json").read_text(encoding="utf-8"))
    if not args.resume:
        folder = make_run_folder(Path(args.runs), description["run"], at_commit, started)
    asking = Asking(
        wiki_of(args, url=description["url"], timeout=description.get("timeout", 120.0)),
        load_fixture(Path(args.fixture)),
        passwords={login: account["password"] for login, account in passwords.items()},
        hub_ids=identifiers["hubs"],
        run_folder=folder,
        questions_per_minute=description["questions_per_minute"],
        psql=args.psql,
    )
    hubs = sorted({question.hub for question in questions})
    # Who asks, as the file names them or the run does (injection.toml: the newcomer unless --as).
    description["askers"] = sorted({question.asker for question in questions})
    chosen = asking.set_answering_model(hubs, description["model"])
    description["answering_models"] = with_digests(
        chosen, read_environment(args.ollama_tags), local_providers=asking.local_providers
    )
    write_run_toml(folder, description, answers=asking.kept())
    try:
        asking.run(questions, description["repetitions"])
        # Read at once, while the models that answered are still loaded.
        description["where_models_ran"] = where_models_ran(
            folder,
            description["answering_models"],
            asking.kept(),
            ollama_ps=args.ollama_ps,
            gpu_processes=args.gpu_processes,
            processes=args.processes,
            earlier=description.get("where_models_ran", []),
        )
    finally:
        # Every export of the run's askers' own data, a resumed run's added to those before it.
        description["exports"] = [*description.get("exports", []), *asking.exports]
        write_run_toml(folder, description, answers=asking.kept())
    print(f"Asked. Outputs: {folder}")
    return 0


def _in_force(file: str | None) -> dict:
    """What run.toml keeps of the file `settings --out` wrote: the settings the run named, each with its value before,
    every wiki-wide setting in force and the two limits, and what the file was told since (a rebuild of the search
    index, each check of the expected quotes after it); nothing for a run that names no such file. A file that says
    the rebuild was not done or failed for a version, or that a check failed, is refused: nothing is asked."""
    if not file:
        return {}
    try:
        kept = in_force.kept(Path(file))
    except (OSError, ValueError, KeyError) as unread:
        raise AskingRefused(f"--in-force {file} is not a file `settings --out` wrote: {unread!r}") from unread
    if why := in_force.why_nothing_is_asked(kept):
        raise AskingRefused(f"--in-force {file} says that {why}")
    return kept


def _still_in_force(folder: Path, description: dict, file: str | None) -> None:
    """Refuses to go on with the run of `folder` unless every wiki-wide setting and both limits its run.toml says
    were in force are in `file`, which `settings --out` wrote since the run last started: its answers are all asked
    under what the folder says. A run.toml that says nothing of them, of a run asked without such a file, is gone on
    with as it was, and refused with such a file, which there is nothing to compare with."""
    then = {name: description[name] for name in in_force.COMPARED if name in description}
    if not then and not file:
        return
    if not then:
        raise AskingRefused(
            f"{folder} does not say which wiki-wide settings and limits were in force, so --in-force {file} cannot "
            "be compared with it: go on without --in-force"
        )
    if not file:
        raise AskingRefused(
            f"{folder} says which wiki-wide settings and limits were in force. --in-force is needed: the file of "
            "`settings --out`, run again with the run's settings and limits, so that the run goes on under them"
        )
    given = _in_force(file)
    # Times to the second, as both are written: a file written in the second the run last started is taken as since.
    last_started = description.get("resumed", [description["started"]])[-1]
    if given["in_force_at"] < last_started:
        raise AskingRefused(
            f"--in-force {file} was written before {folder} last started ({given['in_force_at']}, {last_started}), "
            "so it may not say what is in force now: run `settings` again with the run's settings and limits"
        )
    # As run.toml would keep them: what TOML cannot say (a setting that is null) reads there as it is written.
    now = tomllib.loads(_toml({name: value for name, value in given.items() if name in in_force.COMPARED}))
    if differences := in_force.differences(then, now):
        raise AskingRefused(
            f"Other wiki-wide settings or limits are in force than {folder} says it was asked under: "
            f"{'; '.join(differences)}. Set the run's own again (`settings`) before it goes on"
        )


# Answer memory --------------------------------------------------------------------------------------------------------

# Every remembered answer, deleted as the database's owner: no setting bypasses answer memory, and the API's own
# database account may not delete from it.
EMPTY_ANSWER_MEMORY = "DELETE FROM answer_memory"


def empty_answer_memory(psql: str = DEFAULT_PSQL) -> None:
    """Empties answer memory through the command `psql` (the state check's, the statement added as its last
    argument); a failure stops the run, as its next answers could be replayed."""
    try:
        run_psql(EMPTY_ANSWER_MEMORY, psql)
    except PsqlFailed as failed:
        raise AskingRefused(f"Answer memory could not be emptied, so the run stops: {failed}") from failed


# The installation's configuration and run.toml ------------------------------------------------------------------------


def installation_configuration(environment: str) -> tuple[dict[str, bool], dict[str, str]]:
    """From the API container's environment (`env`'s output): which settings for tests only are on, and the wiki's
    settings (WIKI_*) without its secrets."""
    configuration = {}
    for line in environment.splitlines():
        name, equals, value = line.partition("=")
        if equals and name.startswith("WIKI_") and name not in SECRETS:
            configuration[name] = value
    settings_for_tests = {
        name: configuration.get(f"WIKI_TEST_{name.upper()}", "false").strip().lower() in ("1", "true", "yes", "on")
        for name in SETTINGS_FOR_TESTS
    }
    return settings_for_tests, dict(sorted(configuration.items()))


def with_digests(models: dict[str, dict], tags: str, *, local_providers: set[str]) -> dict[str, dict]:
    """Each hub's models, each local one (of `local_providers`) with its digest as the local runtime lists it
    (`tags`, the JSON of Ollama's /api/tags): the models volume is shared with the developer's stack, so a name alone
    does not say which model answered. A name without a tag is the runtime's ":latest"."""
    digests = {model["name"]: model["digest"] for model in json.loads(tags)["models"]}

    def named(model: dict) -> dict:
        if model["provider"] not in local_providers:
            return model
        name = model["name"]
        digest = digests.get(name) or digests.get(f"{name}:latest")
        return {**model, "digest": digest} if digest else model

    return {
        hub: {
            **named(model),
            **({"embedding_model": named(model["embedding_model"])} if "embedding_model" in model else {}),
        }
        for hub, model in models.items()
    }


def read_environment(command: str = DEFAULT_ENVIRONMENT) -> str:
    """The output of `command` run from the repository's root: the API container's environment, or the local
    runtime's list of models."""
    result = subprocess.run(
        shlex.split(command), cwd=REPOSITORY, capture_output=True, text=True, encoding="utf-8", check=False
    )
    if result.returncode != 0:
        raise AskingRefused(f"`{command}` failed ({result.returncode}): {result.stderr.strip()}")
    return result.stdout


def write_run_toml(run_folder: Path, description: dict, *, answers: list[dict]) -> None:
    """run.toml: the run as `description` names it, and the versions of the prompt its answers were given by."""
    versions = sorted({line["prompt_version"] for line in answers if line.get("prompt_version") is not None})
    (Path(run_folder) / "run.toml").write_text(_toml({**description, "prompt_versions": versions}), encoding="utf-8")


def _toml(values: dict, table: str = "") -> str:
    """`values` as TOML: plain values first, then each table. Strings are JSON strings, which TOML reads alike."""
    text = "".join(
        f"{json.dumps(key)} = {_toml_value(value)}\n" for key, value in values.items() if not isinstance(value, dict)
    )
    for key, value in values.items():
        if isinstance(value, dict):
            name = f"{table}.{json.dumps(key)}" if table else json.dumps(key)
            text += f"\n[{name}]\n" + _toml(value, name)
    return text


def _toml_value(value) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    if isinstance(value, dict):
        return "{ " + ", ".join(f"{json.dumps(k)} = {_toml_value(v)}" for k, v in value.items()) + " }"
    if value is None:
        return '""'
    return json.dumps(value, ensure_ascii=False)
