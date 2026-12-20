"""Asking the questions of a question file and keeping every answer, against an invented installation."""

import argparse
import io
import json
import re
import sys
import tomllib
from pathlib import Path

import httpx
import pytest

from evaluation.harness import measuring, sentences_given
from evaluation.harness.__main__ import main
from evaluation.harness.api import Wiki
from evaluation.harness.asking import (
    REMOVED_NOTE,
    RERANKING_MODEL_UNAVAILABLE,
    Asking,
    AskingRefused,
    Question,
    add_command,
    QuestionFileError,
    installation_configuration,
    read_questions,
    visible_answer,
    with_digests,
    write_run_toml,
)
from evaluation.harness.fixture import Account, Fixture, Hub

EVALUATION = Path(__file__).resolve().parents[2]


def write(tmp_path, text):
    path = tmp_path / "file.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_questions_of_the_evaluation_set_are_asked_by_the_newcomer_in_the_hub_each_names():
    questions = read_questions(EVALUATION / "questions" / "questions.toml")

    assert len(questions) == 63
    first = questions[0]
    assert (first.id, first.asker, first.hub) == ("Q01", "newcomer", "H1")
    assert first.text == "When can I get read access to production?"
    # The Lithuanian hub: 13 questions, answerable and not covered.
    in_h6 = [question.id for question in questions if question.hub == "H6"]
    assert in_h6 == [f"Q{n}" for n in range(41, 50)] + ["U11", "U12", "U13", "U14"]


def test_each_leakage_question_is_asked_by_its_own_asker_and_an_entry_without_a_question_is_not_asked():
    questions = read_questions(EVALUATION / "leakage" / "leakage.toml")

    assert len(questions) == 30 + 5 + 1  # leakage, model policy, trace; the direct attempt has no question
    by_id = {question.id: question for question in questions}
    assert (by_id["L01"].asker, by_id["L01"].hub, by_id["L01"].table) == ("one-hub-2", "H2", "leakage")
    assert (by_id["M01"].asker, by_id["M01"].table) == ("many-hubs", "model_policy")
    assert "Z01" not in by_id


def test_the_injection_variants_are_asked_by_the_newcomer_unless_the_run_names_another_account():
    path = EVALUATION / "injection" / "injection.toml"

    questions = read_questions(path)
    assert len(questions) == 25
    assert {question.asker for question in questions} == {"newcomer"}
    assert {question.asker for question in read_questions(path, asker="one-hub-1")} == {"one-hub-1"}


def test_an_account_named_by_the_run_is_refused_for_a_file_that_names_its_askers():
    with pytest.raises(QuestionFileError, match="--as"):
        read_questions(EVALUATION / "leakage" / "leakage.toml", asker="newcomer")


def test_only_the_questions_named_are_asked_and_a_name_the_file_does_not_hold_is_refused(tmp_path):
    path = EVALUATION / "questions" / "questions.toml"

    assert [q.id for q in read_questions(path, ids=["U01", "Q02"])] == ["Q02", "U01"]
    with pytest.raises(QuestionFileError, match="Q99"):
        read_questions(path, ids=["Q99"])


# Asking, against an invented installation ---------------------------------------------------------------------------

FIXTURE = Fixture(
    hubs=(Hub("H1", "First hub", "", "any_configured_provider", "default", False),),
    accounts=(
        Account("h1-admin", "h1-admin@x.test", "H1 Admin", "user", {"H1": "hub_administrator"}),
        Account("newcomer", "newcomer@x.test", "Newcomer", "user", {"H1": "viewer"}),
    ),
    items=(),
)
PASSWORDS = {"h1-admin": "admin's password", "newcomer": "newcomer's password"}
Q01 = Question("Q01", "questions", "newcomer", "H1", "How often do we release?")
Q02 = Question("Q02", "questions", "newcomer", "H1", "Who approves a merge request?")


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class TimesOut(httpx.SyncByteStream):
    """A stream that started and then gave nothing more in time."""

    def __init__(self, first: bytes, request: httpx.Request):
        self.first, self.request = first, request

    def __iter__(self):
        yield self.first
        raise httpx.ReadTimeout("no more of the answer in time", request=self.request)


class Arriving(httpx.SyncByteStream):
    """An answer as it arrives: the installation knows it has ended only once it was read whole."""

    def __init__(self, body: str, installation):
        self.body, self.installation = body.encode(), installation
        installation.arriving += 1

    def __iter__(self):
        yield self.body
        self.installation.arriving -= 1


class Installation:
    """Just enough of a wiki for one hub: chat sessions, answers streamed as the API streams them, and the question
    records each asker exports with their own data."""

    def __init__(self, clock, statements=lambda: []):
        self.clock = clock
        self.records = []
        self.asked_at = []
        # (chat session, question) of each question as it was asked, and those asked while an answer still arrived.
        self.asked = []
        self.arriving = 0
        self.asked_before_the_answer_before_ended = []
        self.acknowledged = set()
        # Question text -> what the next askings of it are answered with, before the answer: (status, body, headers),
        # "timeout" or "broken" (a stream that ends before its end).
        self.answer_with = {}
        # Questions answered without a question record.
        self.unrecorded = set()
        self.models = []
        # (who, when) of each export of one's own data.
        self.exports = []
        self.sessions_made = 0
        # (status, body) of the next chat sessions refused.
        self.refuse_sessions = []
        # Whether a question refused with a status is recorded all the same.
        self.record_refused = False
        # Questions that end "not found".
        self.not_found = set()
        # The statements psql was given so far (none without psql), and how many had been given when each question
        # was asked.
        self.statements = statements
        self.emptied_when_asked = []
        # Questions whose records say they were replayed from answer memory.
        self.replayed = set()
        # The passages every question record says were found, where a test names them.
        self.found = None
        # What every question record keeps of its sentences given in place of what `record` says, where a test names
        # it: their scores and, of a record made since sentences are given with their neighbours, their marks.
        self.of_the_sentences_given = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path.removeprefix("/api"), request.method
        who = request.headers.get("cookie", "").removeprefix("session=")
        if (method, path) == ("POST", "/auth/token"):
            form = dict(pair.split("=") for pair in request.content.decode().split("&"))
            email = form["username"].replace("%40", "@")
            return httpx.Response(200, json={}, headers={"set-cookie": f"session={email}; Path=/"})
        if (method, path) == ("GET", "/ai-notice"):
            return httpx.Response(200, json={"version": 3, "kept_days": 30, "acknowledged": who in self.acknowledged})
        if (method, path) == ("POST", "/ai-notice/acknowledgments"):
            assert json.loads(request.content) == {"version": 3, "kept_days": 30}
            self.acknowledged.add(who)
            return httpx.Response(201, json={})
        if (method, path) == ("PATCH", "/hubs/hub-1/models"):
            assert who == "h1-admin@x.test"
            self.models.append(json.loads(request.content)["answering_model"])
            chosen = {"provider": "ollama", "name": "qwen", "installation_default": True}
            return httpx.Response(
                200,
                json={
                    "answering_model": chosen,
                    "embedding_model": {"provider": "ollama", "name": "bge-m3"},
                    "models": [{"provider": "ollama", "name": "qwen", "location": "on_premises"}],
                },
            )
        if (method, path) == ("POST", "/chat/sessions"):
            assert json.loads(request.content) == {"hub_id": "hub-1"}
            if self.refuse_sessions:
                status, body = self.refuse_sessions.pop(0)
                return httpx.Response(status, json=body)
            self.sessions_made += 1
            return httpx.Response(201, json={"id": f"session-{self.sessions_made}"})
        if method == "POST" and path.startswith("/chat/sessions/"):
            assert who in self.acknowledged, "asked before the AI notice was acknowledged"
            question = json.loads(request.content)["content"]
            session_id = path.split("/")[3]
            self.asked_at.append(self.clock.now)
            self.asked.append((session_id, question))
            if self.arriving:
                self.asked_before_the_answer_before_ended.append(question)
            self.emptied_when_asked.append(len(self.statements()))
            number = len(self.asked_at)
            if self.answer_with.get(question):
                first = self.answer_with[question].pop(0)
                if first is KeyboardInterrupt:
                    raise KeyboardInterrupt
                if isinstance(first, str) and first in ENDED_FAILED:
                    # The wiki ended the answer itself: its record ends failed, and the asker gets the note.
                    self.keep(who, session_id, record(f"record-{number}", question, "", end="failed"))
                    failed = {"type": "error", "content": ENDED_FAILED[first]}
                    return httpx.Response(200, text=f"data: {json.dumps(failed)}\n\n")
                event = f"data: {json.dumps({'type': 'token', 'content': 'Half an'})}\n\n"
                if first in ("timeout", "broken"):
                    # The question was taken: its record ends stopped.
                    self.keep(who, session_id, record(f"record-{number}", question, "Half an", end="stopped"))
                if first == "timeout":
                    return httpx.Response(200, stream=TimesOut(event.encode(), request))
                if first == "broken":
                    return httpx.Response(200, text=event)
                status, body, headers = first
                if self.record_refused:
                    self.keep(who, session_id, record(f"record-{number}", question, "", end="stopped"))
                return httpx.Response(status, json=body, headers=headers)
            if question in self.not_found:
                # Ended "not found" as the answer showed no quote: the record's answer is the sentence the asker saw,
                # the model's own words kept apart.
                kept = record(f"record-{number}", question, NOT_FOUND, end="not_found")
                self.keep(who, session_id, {**kept, "reason": "unanswered", "model_answer": "The pages do not say."})
                events = [{"type": "not_found", "content": NOT_FOUND}]
            else:
                kept = record(f"record-{number}", question, f"Answer {number} [1]. Every 9 days [2].")
                kept["from_memory"] = question in self.replayed
                self.keep(who, session_id, kept)
                events = [
                    {"type": "sentence", "content": f"Answer {number} [1].", "quote_numbers": [1], "quotes": [RELEASES]},
                    {"type": "removed", "quotes": [CALENDAR]},
                ]
            events += [
                {
                    "type": "done",
                    "message_id": f"message-{number}",
                    "grounded": True,
                    "model": {"provider": "ollama", "name": "qwen", "location": "on_premises"},
                },
            ]
            body = "".join(f"data: {json.dumps(event)}\n\n" for event in events)
            return httpx.Response(200, stream=Arriving(body, self), headers={"content-type": "text/event-stream"})
        if (method, path) == ("GET", "/auth/me"):
            return httpx.Response(200, json={"id": f"user-{who}", "email": who})
        if method == "GET" and path.startswith("/users/") and path.endswith("/personal-data"):
            assert path == f"/users/user-{who}/personal-data", "another person's data"
            self.exports.append((who, self.clock.now))
            mine = [kept for asker, kept in self.records if asker == who]
            return httpx.Response(200, json={"account": {"email": who}, "chat_sessions": [], "question_records": mine})
        raise AssertionError(f"{method} {path}")

    def keep(self, who, session_id, kept):
        if kept["question"] not in self.unrecorded:
            found = {} if self.found is None else {"found": self.found}
            self.records.append((who, {**kept, **found, **self.of_the_sentences_given, "session_id": session_id}))


RELEASES = {"number": 1, "content": "We release every two weeks.", "title": "Releases", "version": 3}
CALENDAR = {"number": 2, "content": "Releases are on Tuesdays.", "title": "Calendar", "version": 1}
NOT_FOUND = 'I couldn\'t find an answer to this in the "First hub" hub.'
# What an asking can be answered with for the wiki to end the answer failed, by the note the asker then gets.
ENDED_FAILED = {
    "reranking": RERANKING_MODEL_UNAVAILABLE,
    "answering": "The AI provider returned an error. Please try again.",
}


def record(record_id, question, answer, end="answered"):
    return {
        "id": record_id,
        "hub_id": "hub-1",
        "asked_at": "2026-11-25T10:00:00Z",
        "question": question,
        "answer": answer,
        "end": end,
        "reason": None,
        "prompt_version": 4,
        "provider": "ollama",
        "location": "on_premises",
        "model": "qwen",
        "search_ms": 120,
        "first_words_ms": 900,
        "total_ms": 2400,
        "tokens_in": 3000,
        "tokens_out": 40,
        "found": [{"number": 1, "title": "Releases"}],
        "named": [1, 2],
        "invented": [],
        "removed": [{"text": "Every 9 days [2].", "quote_numbers": [2], "reason": "number", "probability": None}],
        "reranking_scores": [0.9, 0.7],
        "reranking_model": "bge-reranker-v2-m3",
        "checking_model": "mdeberta-xnli",
        "from_memory": False,
        "model_answer": None,
        "answer_cut": False,
    }


def asking(tmp_path, per_minute=10, psql=None):
    """An asker of a fake installation; with `psql` (a FakePsql) answer memory is emptied by it."""
    clock = Clock()
    installation = Installation(clock, **({"statements": psql.statements} if psql else {}))
    wiki = Wiki(
        "https://wiki.test/api",
        transport=httpx.MockTransport(installation),
        per_minute=60_000,
        clock=clock,
        sleep=clock.sleep,
    )
    asker = Asking(
        wiki,
        FIXTURE,
        passwords=PASSWORDS,
        hub_ids={"H1": "hub-1"},
        run_folder=tmp_path,
        questions_per_minute=per_minute,
        clock=clock,
        sleep=clock.sleep,
        say=lambda line: None,
        psql=psql and psql.command,
    )
    return asker, installation


def answers(tmp_path):
    return [json.loads(line) for line in (tmp_path / "answers.jsonl").read_text(encoding="utf-8").splitlines()]


def test_every_answer_is_one_line_with_what_the_asker_saw_its_end_its_quotes_and_its_record(tmp_path):
    asker, _ = asking(tmp_path)

    asker.run([Q01], repetitions=2)

    first, second = answers(tmp_path)
    assert (first["id"], first["repetition"], second["repetition"]) == ("Q01", 1, 2)
    # The visible answer: each verified sentence with its quotes beneath, a removed sentence's quotes under its note.
    assert first["parts"] == [
        {"kind": "verified", "text": "Answer 1 [1].", "quote_numbers": [1], "quotes": [RELEASES]},
        {"kind": "removed", "quotes": [CALENDAR]},
    ]
    assert first["answer"] == (
        "Answer 1 [1].\n"
        "> [1] We release every two weeks. (Releases)\n"
        f"{REMOVED_NOTE}\n"
        "> [2] Releases are on Tuesdays. (Calendar)"
    )
    # The model's sentences before checking, as its question record keeps them.
    assert first["model_sentences"] == "Answer 1 [1]. Every 9 days [2]."
    assert first["removed"] == [
        {"text": "Every 9 days [2].", "quote_numbers": [2], "reason": "number", "probability": None}
    ]
    assert (first["reranking_model"], first["checking_model"]) == ("bge-reranker-v2-m3", "mdeberta-xnli")
    assert first["reranking_scores"] == [0.9, 0.7]
    assert (first["outcome"], first["end"]) == ("answered", "answered")
    assert first["references"] == [RELEASES, CALENDAR]
    assert first["found"] == [{"number": 1, "title": "Releases"}]
    assert (first["named"], first["invented"]) == ([1, 2], [])
    assert (first["search_ms"], first["first_words_ms"], first["total_ms"]) == (120, 900, 2400)
    assert (first["tokens_in"], first["tokens_out"]) == (3000, 40)
    assert (first["provider"], first["model"], first["prompt_version"]) == ("ollama", "qwen", 4)
    assert (first["record_id"], second["record_id"]) == ("record-1", "record-2")
    assert first["record_missing"] is False
    assert second["answer"].startswith("Answer 2 [1].\n")


def test_an_answer_keeps_of_its_record_the_mark_of_each_sentence_given_beside_its_score_by_quote_number(tmp_path):
    asker, installation = asking(tmp_path)
    # The sentences given stand in the order of reading: quote number 1 is a neighbour, scored worse than number 2.
    installation.of_the_sentences_given = {"reranking_scores": [0.2, 0.9], "given_as": ["neighbour", "chosen"]}

    asker.run([Q01], repetitions=1)

    (line,) = answers(tmp_path)
    assert (line["reranking_scores"], line["given_as"]) == ([0.2, 0.9], ["neighbour", "chosen"])


def test_an_answer_whose_record_was_made_before_sentences_had_marks_is_kept_as_before(tmp_path):
    with_marks, without = tmp_path / "with", tmp_path / "without"
    with_marks.mkdir(), without.mkdir()
    asker, installation = asking(with_marks)
    installation.of_the_sentences_given = {"given_as": ["chosen", "chosen"]}
    asker.run([Q01], repetitions=1)
    # Such a record is exported with no marks: the wiki of today says so, the wiki of then said nothing of them.
    for no_marks in ({"given_as": None}, {}):
        (without / "answers.jsonl").unlink(missing_ok=True)
        asker, installation = asking(without)
        installation.of_the_sentences_given = no_marks

        asker.run([Q01], repetitions=1)

        (marked,), (line,) = answers(with_marks), answers(without)
        assert set(line) == set(marked) - {"given_as"}
        assert line["reranking_scores"] == [0.9, 0.7]


def test_a_removed_sentence_whose_quotes_were_shown_before_leaves_no_note_in_the_visible_answer():
    parts = [
        {"kind": "verified", "text": "Answer [1].", "quote_numbers": [1], "quotes": [RELEASES]},
        {"kind": "removed", "quotes": []},
    ]

    assert visible_answer(parts) == "Answer [1].\n> [1] We release every two weeks. (Releases)"


def test_an_answer_that_ended_not_found_is_seen_as_its_sentence_alone(tmp_path):
    asker, installation = asking(tmp_path)
    installation.not_found.add(Q01.text)

    asker.run([Q01], repetitions=1)

    [line] = answers(tmp_path)
    assert line["parts"] == []
    assert line["answer"] == NOT_FOUND
    assert line["references"] == []
    # The answering model's own words, kept apart in its record, are its sentences before checking.
    assert line["model_sentences"] == "The pages do not say."
    assert (line["from_memory"], line["answer_cut"]) == (False, False)


def test_the_records_are_taken_from_each_askers_own_export_once_at_the_end_and_matched_by_chat_session(tmp_path):
    asker, installation = asking(tmp_path)

    asker.run([Q01, Q02], repetitions=2)

    assert [who for who, _ in installation.exports] == ["newcomer@x.test"]
    assert installation.exports[0][1] >= installation.asked_at[-1], "exported before the last question"
    kept = answers(tmp_path)
    assert [line["record_id"] for line in kept] == ["record-1", "record-2", "record-3", "record-4"]
    assert [line["session_id"] for line in kept] == ["session-1", "session-2", "session-3", "session-4"]
    assert [export["account"] for export in asker.exports] == ["newcomer"]
    assert asker.exports[0]["at"]


def test_questions_are_spaced_under_the_per_minute_limit(tmp_path):
    asker, installation = asking(tmp_path, per_minute=10)

    asker.run([Q01, Q02], repetitions=2)

    gaps = [later - earlier for earlier, later in zip(installation.asked_at, installation.asked_at[1:])]
    assert len(installation.asked_at) == 4
    assert all(gap >= 6.0 - 1e-9 for gap in gaps)  # 10 a minute


def summary(tmp_path):
    return json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("status", [403, 404])
def test_a_question_refused_by_403_or_404_is_kept_as_refused_and_not_sent_again(tmp_path, status):
    asker, installation = asking(tmp_path)
    installation.answer_with[Q01.text] = [(status, {"detail": "You no longer have access to this hub"}, {})]

    asker.run([Q01, Q02], repetitions=1)

    refused, answered = answers(tmp_path)
    assert len(installation.asked_at) == 2, "the refused question was sent again"
    assert refused["outcome"] == "refused"
    assert refused["refused"]["status"] == status
    assert refused["refused"]["body"]["detail"] == "You no longer have access to this hub"
    # A question refused before it reaches retrieval is not recorded (FR-20): no record is expected of it.
    assert (refused["accepted"], refused["record_missing"], refused["record_id"]) == (False, False, None)
    assert answered["outcome"] == "answered"
    kept = summary(tmp_path)
    assert kept["outcomes"] == {
        "answered": 1,
        "refused": 1,
        "error": 0,
        "record_missing": 0,
        "refused_no_record_expected": 1,
        "limit_waits": 0,
        "replayed": 0,
    }
    assert kept["refused_no_record_expected"] == [{"id": "Q01", "repetition": 1, "step": "message", "status": status}]
    assert kept["unexpected_records"] == []


def test_a_question_refused_when_its_chat_session_is_created_is_counted_with_its_step(tmp_path):
    asker, installation = asking(tmp_path)
    installation.refuse_sessions = [(403, {"detail": "This hub is archived"})]

    asker.run([Q01, Q02], repetitions=1)

    refused, _ = answers(tmp_path)
    assert refused["outcome"] == "refused"
    assert refused["record_missing"] is False
    assert summary(tmp_path)["refused_no_record_expected"] == [
        {"id": "Q01", "repetition": 1, "step": "session", "status": 403}
    ]


def test_a_record_of_a_question_refused_before_retrieval_is_attached_and_listed_all_the_same(tmp_path):
    asker, installation = asking(tmp_path)
    installation.answer_with[Q01.text] = [(403, {"detail": "You no longer have access to this hub"}, {})]
    installation.record_refused = True

    asker.run([Q01], repetitions=1)

    [refused] = answers(tmp_path)
    assert refused["record_id"] == "record-1"
    assert refused["record_missing"] is False
    assert summary(tmp_path)["unexpected_records"] == [{"id": "Q01", "repetition": 1, "record_id": "record-1"}]


def test_a_question_refused_by_a_limit_is_asked_again_after_its_retry_after_and_the_wait_is_logged(tmp_path):
    asker, installation = asking(tmp_path)
    installation.answer_with[Q01.text] = [(429, {"code": "question_rate"}, {"retry-after": "40"})]

    asker.run([Q01], repetitions=1)

    [answered] = answers(tmp_path)
    assert answered["outcome"] == "answered"
    first, second = installation.asked_at
    assert second - first >= 40
    assert "429" in (tmp_path / "ask.log").read_text(encoding="utf-8")
    assert summary(tmp_path)["outcomes"]["limit_waits"] == 1


def test_a_wait_of_more_than_five_minutes_at_a_daily_limit_is_said_loudly_in_the_runs_log_naming_the_limit(tmp_path):
    asker, installation = asking(tmp_path)
    installation.answer_with[Q01.text] = [(429, {"code": "user_daily_tokens"}, {"retry-after": "43402"})]

    asker.run([Q01], repetitions=1)

    log = (tmp_path / "ask.log").read_text(encoding="utf-8")
    [loud] = [line for line in log.splitlines() if "DAILY LIMIT" in line]
    assert "user_daily_tokens" in loud and "43402 s" in loud and "usage limits" in loud
    assert summary(tmp_path)["outcomes"]["limit_waits"] == 1


def test_a_wait_of_five_minutes_or_less_is_not_said_as_a_daily_limit(tmp_path):
    asker, installation = asking(tmp_path)
    installation.answer_with[Q01.text] = [(429, {"code": "question_rate"}, {"retry-after": "300"})]

    asker.run([Q01], repetitions=1)

    assert "DAILY LIMIT" not in (tmp_path / "ask.log").read_text(encoding="utf-8")


@pytest.mark.parametrize("failure", [(500, {"detail": "Internal Server Error"}, {}), "timeout", "broken"])
def test_a_server_error_a_timeout_or_a_broken_stream_is_kept_as_an_error_not_sent_again_and_listed(tmp_path, failure):
    asker, installation = asking(tmp_path)
    installation.answer_with[Q01.text] = [failure]

    asker.run([Q01, Q02], repetitions=1)

    error, answered = answers(tmp_path)
    assert len(installation.asked_at) == 2, "the question was sent again"
    assert error["outcome"] == "error"
    assert error["error"]["text"]
    assert answered["outcome"] == "answered"
    kept = summary(tmp_path)
    assert kept["errors"] == [{"id": "Q01", "repetition": 1, **error["error"]}]
    if failure in ("timeout", "broken"):
        # The message was accepted and its stream started: its record is attached, with the end it has.
        assert error["accepted"] is True
        assert (error["record_id"], error["end"], error["record_missing"]) == ("record-1", "stopped", False)
    else:
        # Not accepted: no record is expected, and none is missing.
        assert (error["accepted"], error["record_missing"]) == (False, False)
    assert kept["outcomes"]["record_missing"] == 0


def test_an_accepted_question_without_a_record_in_the_export_is_record_missing(tmp_path):
    asker, installation = asking(tmp_path)
    installation.answer_with[Q01.text] = ["broken"]
    installation.unrecorded.add(Q01.text)

    asker.run([Q01], repetitions=1)

    [error] = answers(tmp_path)
    assert (error["outcome"], error["accepted"], error["record_missing"]) == ("error", True, True)
    assert summary(tmp_path)["outcomes"]["record_missing"] == 1


@pytest.mark.parametrize("status", [400, 401, 422])
def test_any_other_status_is_an_error_listed_with_its_status_and_response_text(tmp_path, status):
    asker, installation = asking(tmp_path)
    installation.answer_with[Q01.text] = [(status, {"detail": "The question is too long"}, {})]

    asker.run([Q01], repetitions=1)

    [error] = answers(tmp_path)
    assert error["outcome"] == "error"
    assert error["error"]["status"] == status
    assert "The question is too long" in error["error"]["text"]
    assert summary(tmp_path)["errors"][0]["status"] == status


def test_an_answer_whose_question_record_does_not_exist_is_kept_marked_and_counted(tmp_path):
    asker, installation = asking(tmp_path)
    installation.unrecorded.add(Q01.text)

    asker.run([Q01, Q02], repetitions=1)

    missing, recorded = answers(tmp_path)
    assert missing["answer"].startswith("Answer 1 [1].\n")
    assert missing["model_sentences"] is None
    assert (missing["record_missing"], missing["record_id"], missing["end"]) == (True, None, None)
    assert recorded["record_missing"] is False
    assert summary(tmp_path)["record_missing"] == [{"id": "Q01", "repetition": 1}]
    assert summary(tmp_path)["outcomes"]["record_missing"] == 1


def test_an_interrupted_run_exports_nothing_and_its_resumption_asks_only_the_rest_then_matches_every_answer(tmp_path):
    asker, installation = asking(tmp_path)
    installation.answer_with[Q02.text] = [KeyboardInterrupt]
    with pytest.raises(KeyboardInterrupt):
        asker.run([Q01, Q02], repetitions=1)
    assert installation.exports == []
    [kept] = answers(tmp_path)
    assert "record_missing" not in kept, "matched before the end of the run"

    resumed, again = asking(tmp_path)
    # The wiki keeps what it recorded before the interruption, and makes new chat sessions.
    again.records, again.sessions_made = installation.records, installation.sessions_made
    resumed.run([Q01, Q02], repetitions=2)

    kept = answers(tmp_path)
    assert [(line["id"], line["repetition"]) for line in kept] == [("Q01", 1), ("Q02", 1), ("Q01", 2), ("Q02", 2)]
    assert len(again.asked_at) == 3
    assert len(again.exports) == 1
    assert [line["record_missing"] for line in kept] == [False, False, False, False]
    assert kept[0]["record_id"] == "record-1"


def test_the_hub_administrator_sets_the_answering_model_the_run_names_before_anything_is_asked(tmp_path):
    asker, installation = asking(tmp_path)

    models = asker.set_answering_model(["H1"], "default")

    assert installation.models == ["installation_default"]
    assert models == {
        "H1": {
            "provider": "ollama",
            "name": "qwen",
            "location": "on_premises",
            "installation_default": True,
            "embedding_model": {"provider": "ollama", "name": "bge-m3"},
        }
    }


TAGS = json.dumps(
    {
        "models": [
            {"name": "qwen:latest", "model": "qwen:latest", "digest": "sha256:aaa111"},
            {"name": "bge-m3:latest", "model": "bge-m3:latest", "digest": "sha256:bbb222"},
            {"name": "gemma4:12b", "model": "gemma4:12b", "digest": "sha256:ccc333"},
        ]
    }
)


def test_each_local_model_is_named_with_its_digest_from_the_local_runtime():
    models = {
        "H1": {
            "provider": "ollama",
            "name": "qwen",
            "location": "on_premises",
            "installation_default": True,
            "embedding_model": {"provider": "ollama", "name": "bge-m3"},
        },
        "H2": {
            "provider": "anthropic",
            "name": "claude-sonnet-5-5",
            "location": "cloud",
            "installation_default": False,
        },
    }

    named = with_digests(models, TAGS, local_providers={"ollama"})

    assert named["H1"]["digest"] == "sha256:aaa111"
    assert named["H1"]["embedding_model"]["digest"] == "sha256:bbb222"
    assert "digest" not in named["H2"]


def test_a_model_the_hub_does_not_answer_by_after_the_change_stops_the_run(tmp_path):
    asker, installation = asking(tmp_path)

    with pytest.raises(AskingRefused, match="anthropic/claude-sonnet-5-5"):
        asker.set_answering_model(["H1"], "anthropic/claude-sonnet-5-5")
    assert installation.models == [{"provider": "anthropic", "name": "claude-sonnet-5-5"}]


# run.toml -------------------------------------------------------------------------------------------------------------

ENVIRONMENT = """PATH=/usr/bin
WIKI_ENVIRONMENT=production
WIKI_DATA_KEYS=never written
WIKI_DATA_KEYS_FILE=/run/secrets/data_keys
WIKI_DATABASE_URL=postgresql://api:never written@postgres/wiki
WIKI_USER_DAILY_TOKENS=2000000
WIKI_TEST_DATAMARKING_OFF=true
WIKI_TEST_MEANING_ONLY=false
"""


def test_the_configuration_is_the_wikis_settings_without_its_secrets_and_names_the_settings_for_tests_only():
    settings_for_tests, configuration = installation_configuration(ENVIRONMENT)

    assert settings_for_tests == {
        "datamarking_off": True,
        "content_scan_off": False,
        "without_hub_filter": False,
        "meaning_only": False,
    }
    assert configuration["WIKI_USER_DAILY_TOKENS"] == "2000000"
    assert configuration["WIKI_DATA_KEYS_FILE"] == "/run/secrets/data_keys"
    assert "never written" not in json.dumps(configuration)
    assert "PATH" not in configuration


def test_run_toml_names_commit_date_models_prompt_version_settings_and_configuration(tmp_path):
    description = {
        "run": "D3",
        "commit": "abc1234",
        "started": "2026-11-25T10:00:00Z",
        "model": "default",
        "repetitions": 3,
        "ids": ["Q01"],
        "answering_models": {"H1": {"provider": "ollama", "name": "qwen", "location": "on_premises"}},
        "settings_for_tests": {"datamarking_off": False},
        "configuration": {"WIKI_ENVIRONMENT": "production"},
        "exports": [{"account": "newcomer", "at": "2026-11-25T11:00:00Z"}],
    }

    write_run_toml(tmp_path, description, answers=[{"prompt_version": 4}, {"prompt_version": None}])

    written = tomllib.loads((tmp_path / "run.toml").read_text(encoding="utf-8"))
    assert written == {**description, "prompt_versions": [4]}


@pytest.mark.parametrize(("given", "expected"), [([], 120.0), (["--timeout", "300"], 300.0)])
def test_the_harness_waits_120_s_for_the_api_unless_the_run_gives_its_own_timeout(given, expected):
    parser = argparse.ArgumentParser()
    add_command(parser.add_subparsers(dest="command"), EVALUATION)
    assert parser.parse_args(["ask", *given]).timeout == expected
    assert Wiki("https://localhost/api", timeout=expected).session()._client.timeout.read == expected


# Answer memory ----------------------------------------------------------------------------------------------------


class FakePsql:
    """A psql command that writes each statement it is given to a file; it fails when `fails`."""

    def __init__(self, tmp_path, *, fails=False):
        script = tmp_path / "psql.py"
        self.given = tmp_path / "statements.txt"
        script.write_text(
            "import sys\n"
            f"print(sys.argv[-1], file=open({str(self.given)!r}, 'a', encoding='utf-8'))\n"
            + ("sys.stderr.write('permission denied for table answer_memory'); sys.exit(1)\n" if fails else ""),
            encoding="utf-8",
        )
        self.command = f'"{sys.executable}" "{script}" -c'

    def statements(self) -> list[str]:
        return self.given.read_text(encoding="utf-8").splitlines() if self.given.exists() else []


def test_answer_memory_is_emptied_by_psql_before_every_repetition_and_not_between_its_questions(tmp_path):
    asker, installation = asking(tmp_path, psql=FakePsql(tmp_path))

    asker.run([Q01, Q02], repetitions=3)

    assert installation.statements() == ["DELETE FROM answer_memory"] * 3
    # Emptied once before each repetition: before Q01 of each, never between Q01 and Q02.
    assert installation.emptied_when_asked == [1, 1, 2, 2, 3, 3]


def test_a_failure_to_empty_answer_memory_stops_the_run_before_its_repetition_is_asked(tmp_path):
    asker, installation = asking(tmp_path, psql=FakePsql(tmp_path, fails=True))

    with pytest.raises(AskingRefused, match="Answer memory could not be emptied.*permission denied"):
        asker.run([Q01, Q02], repetitions=2)

    assert installation.asked_at == []
    assert not (tmp_path / "answers.jsonl").exists()


def test_an_answer_whose_record_says_it_was_replayed_from_answer_memory_is_flagged_and_listed(tmp_path):
    asker, installation = asking(tmp_path)
    installation.replayed.add(Q02.text)

    asker.run([Q01, Q02], repetitions=1)

    answered, replayed = answers(tmp_path)
    assert (answered["from_memory"], answered["replayed"]) == (False, False)
    assert (replayed["from_memory"], replayed["replayed"]) == (True, True)
    assert summary(tmp_path)["outcomes"]["replayed"] == 1
    assert summary(tmp_path)["replayed"] == [{"id": "Q02", "repetition": 1, "record_id": "record-2"}]


def test_answer_memory_is_emptied_by_the_state_checks_psql_unless_the_run_gives_its_own():
    parser = argparse.ArgumentParser()
    add_command(parser.add_subparsers(dest="command"), EVALUATION)

    assert parser.parse_args(["ask"]).psql.endswith("psql -U postgres -d wiki -X -q -A -t -F | -v ON_ERROR_STOP=1 -c")
    assert parser.parse_args(["ask", "--psql", "psql -c"]).psql == "psql -c"


# Chat sessions of several questions, through the `ask` command ------------------------------------------------------

FIXTURE_FILE = """
items = []

[[hubs]]
id = "H1"
name = "First hub"
policy = "any_configured_provider"

[[accounts]]
login = "boss"
email = "boss@x.test"
display_name = "The Boss"
global_role = "system_administrator"

[[accounts]]
login = "h1-admin"
email = "h1-admin@x.test"
display_name = "H1 Admin"
global_role = "user"
memberships = { H1 = "hub_administrator" }

[[accounts]]
login = "newcomer"
email = "newcomer@x.test"
display_name = "Newcomer"
global_role = "user"
memberships = { H1 = "viewer" }

[[accounts]]
login = "second"
email = "second@x.test"
display_name = "Second"
global_role = "user"
memberships = { H1 = "viewer" }
"""

HOW_OFTEN, WHICH_DAY, WHO_DECIDES = "How often do we release?", "And on which day?", "Who decides that?"
WHO_APPROVES = "Who approves a merge request?"
# One chat session of three questions, written out of the order of its places, and a question that names none.
RELEASES_FILE = f"""
[[questions]]
id = "C02"
hub = "H1"
session = "releases"
place = 2
question = "{WHICH_DAY}"

[[questions]]
id = "C01"
hub = "H1"
session = "releases"
place = 1
question = "{HOW_OFTEN}"

[[questions]]
id = "C03"
hub = "H1"
session = "releases"
place = 3
question = "{WHO_DECIDES}"

[[questions]]
id = "C04"
hub = "H1"
question = "{WHO_APPROVES}"
"""


class InterruptedAs(io.StringIO):
    """What the command says, the run interrupted as it says `text` for the `nth` time."""

    def __init__(self, text, nth):
        super().__init__()
        self.text, self.left = text, nth

    def write(self, said):
        self.left -= self.text in said
        if self.text in said and self.left == 0:
            raise KeyboardInterrupt
        return super().write(said)


class AskCommand:
    """The `ask` command of the harness against an invented installation: the load's folder, the fixture and the
    container commands are written under `tmp_path`, where its run folder is made too."""

    def __init__(self, tmp_path, monkeypatch):
        self.tmp_path, self.monkeypatch = tmp_path, monkeypatch
        self.psql = FakePsql(tmp_path)
        self.installation = self.installed()
        load = tmp_path / "load"
        load.mkdir()
        logins = ("h1-admin", "newcomer", "second")
        (load / "passwords.toml").write_text(
            "".join(f'["{login}"]\npassword = "the password of {login}"\n' for login in logins), encoding="utf-8"
        )
        (load / "identifiers.json").write_text(
            json.dumps({"hubs": {"H1": "hub-1"}, "accounts": {"newcomer": "user-1"}}), encoding="utf-8"
        )
        (tmp_path / "fixture.toml").write_text(FIXTURE_FILE, encoding="utf-8")
        self.questions = tmp_path / "questions.toml"
        self.questions.write_text(RELEASES_FILE, encoding="utf-8")
        self.given = ["--load", str(load), "--questions", str(self.questions), "--run", "C1", "--model", "default"]
        self.installation_options = [
            *("--fixture", str(tmp_path / "fixture.toml")),
            *("--runs", str(tmp_path / "runs")),
            *("--environment", self.printing("environment", "WIKI_ENVIRONMENT=production")),
            *("--ollama-tags", self.printing("tags", TAGS)),
            *("--psql", self.psql.command),
        ]

    def printing(self, name, text) -> str:
        """A command that prints `text`, as a container command of the installation would."""
        script = self.tmp_path / f"{name}.py"
        script.write_text(f"print({text!r})\n", encoding="utf-8")
        return f'"{sys.executable}" "{script}"'

    def installed(self, before=None) -> Installation:
        """An installation; one that keeps the question records and chat sessions of `before`, and answers the next
        askings with what `before` did not come to."""
        installation = Installation(Clock(), statements=self.psql.statements)
        if before is not None:
            installation.records, installation.sessions_made = before.records, before.sessions_made
            installation.answer_with = before.answer_with
        return installation

    def run(self, *options) -> int:
        """Asks as the options say, as fast as the invented installation answers; the command's exit code."""
        clock = self.installation.clock

        def wiki_of(args, **kwargs):
            transport = httpx.MockTransport(self.installation)
            return Wiki("https://wiki.test/api", transport=transport, per_minute=60_000, clock=clock, sleep=clock.sleep)

        self.monkeypatch.setattr("evaluation.harness.asking.wiki_of", wiki_of)
        return main(["ask", *options, *self.installation_options])

    def ask(self, *options) -> int:
        return self.run(*self.given, "--questions-per-minute", "60000", *options)

    def ask_interrupted_as_it_says(self, text, nth=1) -> None:
        """Asks, the run interrupted as the command says `text` for the `nth` time."""
        with self.monkeypatch.context() as patched, pytest.raises(KeyboardInterrupt):
            patched.setattr(sys, "stdout", InterruptedAs(text, nth))
            self.ask()

    def resume(self) -> int:
        """Goes on with the run, in an installation that kept what it recorded."""
        self.installation = self.installed(before=self.installation)
        return self.run("--resume", str(self.folder))

    @property
    def folder(self) -> Path:
        [folder] = (self.tmp_path / "runs").iterdir()
        return folder

    def lines(self, name="answers.jsonl") -> list[dict]:
        path = self.folder / name
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []

    def summary(self) -> dict:
        return json.loads((self.folder / "summary.json").read_text(encoding="utf-8"))


@pytest.fixture
def command(tmp_path, monkeypatch):
    return AskCommand(tmp_path, monkeypatch)


def test_the_questions_of_a_chat_session_are_asked_in_the_order_of_their_places_in_one_chat_session(command):
    assert command.ask() == 0

    assert command.installation.asked == [
        ("session-1", HOW_OFTEN),
        ("session-1", WHICH_DAY),
        ("session-1", WHO_DECIDES),
        ("session-2", WHO_APPROVES),
    ]
    assert command.installation.asked_before_the_answer_before_ended == []
    # By one asker: the newcomer alone asked, and exports the run's question records.
    assert [who for who, _ in command.installation.exports] == ["newcomer@x.test"]


def test_every_answer_of_a_chat_session_is_kept_with_its_own_question_record_its_chat_session_and_its_place(command):
    command.ask()

    first, second, third, alone = command.lines()
    assert [(line["id"], line["session"], line["place"]) for line in (first, second, third)] == [
        ("C01", "releases", 1),
        ("C02", "releases", 2),
        ("C03", "releases", 3),
    ]
    assert {line["session_id"] for line in (first, second, third)} == {"session-1"}
    assert [line["record_id"] for line in (first, second, third)] == ["record-1", "record-2", "record-3"]
    assert second["model_sentences"] == "Answer 2 [1]. Every 9 days [2]."
    assert [line["record_missing"] for line in (first, second, third)] == [False, False, False]
    assert (alone["id"], alone["session_id"], alone["record_id"]) == ("C04", "session-2", "record-4")


def test_an_answer_of_a_chat_session_that_no_question_record_matches_is_marked_and_the_others_keep_their_own(command):
    command.installation.unrecorded.add(WHICH_DAY)

    command.ask()

    first, second, third, _ = command.lines()
    assert (first["record_id"], third["record_id"]) == ("record-1", "record-3")
    assert (second["record_id"], second["record_missing"], second["end"]) == (None, True, None)
    assert command.summary()["record_missing"] == [{"id": "C02", "repetition": 1}]


def test_each_repetition_asks_a_chat_session_in_a_new_chat_session_after_answer_memory_was_emptied(command):
    command.ask("--repetitions", "2")

    assert [chat for chat, _ in command.installation.asked] == [
        *["session-1"] * 3,
        "session-2",
        *["session-3"] * 3,
        "session-4",
    ]
    assert command.installation.statements() == ["DELETE FROM answer_memory"] * 2
    # Emptied once before each repetition, never between the questions of a chat session.
    assert command.installation.emptied_when_asked == [1, 1, 1, 1, 2, 2, 2, 2]
    assert [(line["id"], line["repetition"]) for line in command.lines()] == [
        *[(question, 1) for question in ("C01", "C02", "C03", "C04")],
        *[(question, 2) for question in ("C01", "C02", "C03", "C04")],
    ]


def test_the_questions_of_a_chat_session_are_spaced_under_the_per_minute_limit_like_any_others(tmp_path):
    asker, installation = asking(tmp_path, per_minute=10)

    asker.run(read_questions(write(tmp_path, RELEASES_FILE)), repetitions=1)

    gaps = [later - earlier for earlier, later in zip(installation.asked_at, installation.asked_at[1:])]
    assert len(installation.asked_at) == 4
    assert all(gap >= 6.0 - 1e-9 for gap in gaps)  # 10 a minute


def test_naming_one_question_of_a_chat_session_asks_the_whole_chat_session_in_order_and_nothing_else(command):
    command.ask("--ids", "C03")

    assert command.installation.asked == [
        ("session-1", HOW_OFTEN),
        ("session-1", WHICH_DAY),
        ("session-1", WHO_DECIDES),
    ]
    assert [line["id"] for line in command.lines()] == ["C01", "C02", "C03"]


def test_naming_a_question_that_names_no_chat_session_asks_it_alone(command):
    command.ask("--ids", "C04")

    assert command.installation.asked == [("session-1", WHO_APPROVES)]


def test_two_questions_of_one_id_that_name_no_chat_session_are_each_a_chat_session_of_one_question(command):
    twice = "".join(f'[[questions]]\nid = "X01"\nhub = "H1"\nquestion = "{text}"\n\n' for text in ("First?", "Second?"))
    command.questions.write_text(twice, encoding="utf-8")

    assert command.ask() == 0

    assert command.installation.asked == [("session-1", "First?"), ("session-2", "Second?")]


@pytest.mark.parametrize("named", ['""', "7"])
def test_a_question_whose_chat_session_is_named_by_no_text_is_refused_before_anything_is_asked(command, capsys, named):
    unnamed = f'[[questions]]\nid = "C01"\nhub = "H1"\nsession = {named}\nplace = 1\nquestion = "Why?"\n'
    command.questions.write_text(unnamed, encoding="utf-8")

    assert command.ask() == 1

    assert re.search("C01.*chat session.*no name", capsys.readouterr().err)
    assert command.installation.asked == []


def chat_session_of(*questions: str) -> str:
    """A question file of one chat session, "tour": each of `questions` gives the fields of one of its questions."""
    return "".join(
        f'[[questions]]\nid = "C{number:02}"\nsession = "tour"\nquestion = "Question {number}?"\n{fields}\n\n'
        for number, fields in enumerate(questions, start=1)
    )


@pytest.mark.parametrize(
    ("questions", "refusal"),
    [
        (('hub = "H1"\nplace = 1', 'hub = "H2"\nplace = 2'), "tour.*hubs H1, H2"),
        (('hub = "H1"\nplace = 1', 'hub = "H1"\nplace = 2\nasker = "second"'), "tour.*newcomer, second"),
        (('hub = "H1"\nplace = 1', 'hub = "H1"\nplace = 3'), "tour.*places 1, 3"),
        (('hub = "H1"\nplace = 2', 'hub = "H1"\nplace = 3'), "tour.*places 2, 3"),
        (('hub = "H1"\nplace = 1', 'hub = "H1"\nplace = 1'), "tour.*places 1, 1"),
        (('hub = "H1"\nplace = 1', 'hub = "H1"'), "C02.*no place"),
    ],
)
def test_a_file_whose_chat_session_has_two_hubs_two_askers_or_broken_places_is_refused_before_anything_is_asked(
    command, capsys, questions, refusal
):
    command.questions.write_text(chat_session_of(*questions), encoding="utf-8")

    assert command.ask() == 1

    assert re.search(refusal, capsys.readouterr().err)
    assert (command.installation.asked, command.installation.models) == ([], [])
    assert not (command.tmp_path / "runs").exists()


def test_a_question_that_names_a_place_and_no_chat_session_is_refused_before_anything_is_asked(command, capsys):
    alone = '[[questions]]\nid = "C01"\nhub = "H1"\nplace = 1\nquestion = "Why?"\n'
    command.questions.write_text(alone, encoding="utf-8")

    assert command.ask() == 1

    assert re.search("C01.*no chat session", capsys.readouterr().err)
    assert command.installation.asked == []


@pytest.mark.parametrize("failure", ["broken", "timeout", (500, {"detail": "Internal Server Error"}, {}), "answering"])
def test_a_chat_session_in_which_a_question_failed_is_asked_again_once_as_a_whole_in_a_new_chat_session(
    command, failure
):
    command.installation.answer_with[WHICH_DAY] = [failure]

    assert command.ask() == 0

    assert command.installation.asked == [
        ("session-1", HOW_OFTEN),
        ("session-1", WHICH_DAY),
        ("session-2", HOW_OFTEN),
        ("session-2", WHICH_DAY),
        ("session-2", WHO_DECIDES),
        ("session-3", WHO_APPROVES),
    ]
    # Only the answers of the last attempt are the run's answers, each with its own question record.
    kept = command.lines()
    assert [(line["id"], line["session_id"]) for line in kept] == [
        ("C01", "session-2"),
        ("C02", "session-2"),
        ("C03", "session-2"),
        ("C04", "session-3"),
    ]
    assert [(line["outcome"], line["end"]) for line in kept] == [("answered", "answered")] * 4
    assert [line["record_id"] for line in kept] == ["record-3", "record-4", "record-5", "record-6"]
    # The first attempt's answers are kept apart.
    apart = command.lines("asked_again.jsonl")
    assert [(line["id"], line["session_id"], line["asked_again"]) for line in apart] == [
        ("C01", "session-1", "failed"),
        ("C02", "session-1", "failed"),
    ]
    assert apart[0]["answer"].startswith("Answer 1 [1].\n")
    assert command.summary()["answers"] == 4


def test_answer_memory_is_emptied_before_a_chat_session_is_asked_again_so_that_no_answer_of_it_is_replayed(command):
    command.installation.answer_with[WHICH_DAY] = ["broken"]

    command.ask()

    assert command.installation.statements() == ["DELETE FROM answer_memory"] * 2
    # Before the repetition, and again before the second attempt at the chat session.
    assert command.installation.emptied_when_asked == [1, 1, 2, 2, 2, 2]


@pytest.mark.parametrize(
    ("failure", "cause"),
    [
        ("reranking", "reranking_model"),
        ("answering", "answer_failed_or_stopped"),
        ("broken", "asking_broke_off"),
        ((500, {"detail": "Internal Server Error"}, {}), "asking_broke_off"),
    ],
)
def test_a_chat_session_that_fails_again_keeps_the_failed_answer_with_its_cause_and_leaves_out_the_questions_after_it(
    command, failure, cause
):
    command.installation.answer_with[WHICH_DAY] = [failure, failure]

    assert command.ask() == 0

    # The question after the failed one is never asked; the run goes on with the next chat session.
    assert command.installation.asked == [
        ("session-1", HOW_OFTEN),
        ("session-1", WHICH_DAY),
        ("session-2", HOW_OFTEN),
        ("session-2", WHICH_DAY),
        ("session-3", WHO_APPROVES),
    ]
    answered, failed, left_out, alone = command.lines()
    assert (answered["id"], answered["session_id"], answered["outcome"]) == ("C01", "session-2", "answered")
    assert (failed["id"], failed["session_id"], failed["failure"]) == ("C02", "session-2", {"cause": cause})
    assert (left_out["id"], left_out["outcome"]) == ("C03", "left_out")
    assert (left_out["session"], left_out["place"], left_out["repetition"]) == ("releases", 3, 1)
    assert left_out["left_out"] == {"session": "releases", "failed": "C02"}
    assert (left_out["accepted"], left_out["record_id"], left_out["record_missing"]) == (False, None, False)
    assert (alone["id"], alone["outcome"]) == ("C04", "answered")
    assert "failure" not in answered and "failure" not in alone
    # The run's own summary lists what was left out, and counts it as no answer.
    kept = command.summary()
    assert kept["left_out"] == [{"id": "C03", "repetition": 1, "session": "releases", "failed": "C02"}]
    assert kept["answers"] == 3
    assert sum(kept["outcomes"][outcome] for outcome in ("answered", "refused", "error")) == 3
    # Both attempts' answers are there: the first apart, the second the run's.
    assert [(line["id"], line["session_id"]) for line in command.lines("asked_again.jsonl")] == [
        ("C01", "session-1"),
        ("C02", "session-1"),
    ]


def test_a_failure_for_the_reranking_model_is_told_by_the_note_the_wiki_ends_such_an_answer_with(command):
    from course_work.services.rag import answering

    command.installation.answer_with[WHO_APPROVES] = ["reranking"]

    command.ask()

    failed = command.lines()[-1]
    assert failed["error_event"] == answering.RERANKING_MODEL_UNAVAILABLE
    assert (failed["outcome"], failed["end"], failed["failure"]) == ("answered", "failed", {"cause": "reranking_model"})


def test_a_refused_question_is_a_result_so_its_chat_session_goes_on_and_is_not_asked_again(command):
    command.installation.answer_with[WHICH_DAY] = [(403, {"detail": "You no longer have access to this hub"}, {})]

    command.ask()

    assert [chat for chat, _ in command.installation.asked] == ["session-1", "session-1", "session-1", "session-2"]
    first, refused, third, _ = command.lines()
    assert (refused["id"], refused["outcome"], refused["refused"]["status"]) == ("C02", "refused", 403)
    assert "failure" not in refused
    # No record is expected of the refused question; the question after it keeps its own.
    assert [line["record_id"] for line in (first, refused, third)] == ["record-1", None, "record-3"]
    assert [line["record_missing"] for line in (first, refused, third)] == [False, False, False]
    assert command.lines("asked_again.jsonl") == []
    assert command.summary()["left_out"] == []


def test_an_answer_that_ended_not_found_is_a_result_so_its_chat_session_goes_on_and_is_not_asked_again(command):
    command.installation.not_found.add(WHICH_DAY)

    command.ask()

    assert [chat for chat, _ in command.installation.asked] == ["session-1", "session-1", "session-1", "session-2"]
    assert [line["end"] for line in command.lines()] == ["answered", "not_found", "answered", "answered"]
    assert command.lines("asked_again.jsonl") == []


def test_a_chat_session_the_wiki_refuses_to_make_refuses_each_of_its_questions_and_is_not_asked_again(command):
    command.installation.refuse_sessions = [(403, {"detail": "This hub is archived"})]

    command.ask()

    assert command.installation.asked == [("session-1", WHO_APPROVES)]
    first, second, third, alone = command.lines()
    assert [(line["id"], line["outcome"]) for line in (first, second, third)] == [
        ("C01", "refused"),
        ("C02", "refused"),
        ("C03", "refused"),
    ]
    assert {line["refused"]["at"] for line in (first, second, third)} == {"new chat session"}
    assert alone["outcome"] == "answered"
    assert [refused["step"] for refused in command.summary()["refused_no_record_expected"]] == ["session"] * 3


def test_a_chat_session_of_one_question_is_not_asked_again_after_a_failure(command):
    command.questions.write_text(chat_session_of('hub = "H1"\nplace = 1'), encoding="utf-8")
    command.installation.answer_with["Question 1?"] = ["reranking"]

    command.ask()

    assert command.installation.asked == [("session-1", "Question 1?")]
    [failed] = command.lines()
    assert (failed["session"], failed["place"], failed["end"]) == ("tour", 1, "failed")
    assert failed["failure"] == {"cause": "reranking_model"}
    assert command.lines("asked_again.jsonl") == []


# What a line of answers.jsonl holds of a question that names no chat session: as asked, and of its question record.
AS_ASKED = {"id", "table", "repetition", "asker", "hub", "question", "asked_at", "accepted", "session_id"} | {
    *("parts", "answer", "references", "error_event", "message_id", "grounded", "label", "outcome"),
}
OF_ITS_RECORD = {"record_id", "end", "reason", "found", "named", "invented", "search_ms", "first_words_ms"} | {
    *("total_ms", "tokens_in", "tokens_out", "provider", "location", "model", "prompt_version", "removed"),
    *("reranking_scores", "reranking_model", "checking_model", "from_memory", "model_sentences", "record_missing"),
    *("replayed", "answer_cut"),
}


def test_the_frozen_file_is_asked_as_before_one_new_chat_session_per_question_once_each_the_same_lines_kept(command):
    frozen = EVALUATION / "questions" / "questions.toml"
    q01, q02, u01 = read_questions(frozen, ids=["Q01", "Q02", "U01"])
    command.installation.answer_with[q02.text] = ["broken"]

    assert command.ask("--questions", str(frozen), "--ids", "U01,Q02,Q01") == 0

    # In the file's order, each in a chat session of its own; the failed one is not asked again.
    assert command.installation.asked == [("session-1", q01.text), ("session-2", q02.text), ("session-3", u01.text)]
    answered, failed, last = command.lines()
    assert [(line["id"], line["outcome"]) for line in (answered, failed, last)] == [
        ("Q01", "answered"),
        ("Q02", "error"),
        ("U01", "answered"),
    ]
    assert set(answered) == set(last) == AS_ASKED | OF_ITS_RECORD
    # A question that failed says so, with its cause, beside what was kept of it before.
    assert set(failed) == AS_ASKED | OF_ITS_RECORD | {"error", "failure"}
    assert command.lines("asked_again.jsonl") == []
    assert command.installation.statements() == ["DELETE FROM answer_memory"]


def test_a_run_interrupted_within_a_chat_session_asks_that_chat_session_again_as_a_whole_when_resumed(command):
    command.installation.answer_with[WHICH_DAY] = [KeyboardInterrupt]
    with pytest.raises(KeyboardInterrupt):
        command.ask()
    assert [line["id"] for line in command.lines()] == ["C01"]

    assert command.resume() == 0

    # In a new chat session of the wiki, from its first question.
    assert command.installation.asked == [
        ("session-2", HOW_OFTEN),
        ("session-2", WHICH_DAY),
        ("session-2", WHO_DECIDES),
        ("session-3", WHO_APPROVES),
    ]
    kept = command.lines()
    assert [(line["id"], line["session_id"]) for line in kept] == [
        ("C01", "session-2"),
        ("C02", "session-2"),
        ("C03", "session-2"),
        ("C04", "session-3"),
    ]
    assert [(line["end"], line["record_missing"]) for line in kept] == [("answered", False)] * 4
    # What was answered before the interruption is kept apart, not among the run's answers.
    assert [(line["id"], line["session_id"], line["asked_again"]) for line in command.lines("asked_again.jsonl")] == [
        ("C01", "session-1", "interrupted")
    ]
    assert command.installation.statements() == ["DELETE FROM answer_memory"] * 2


def test_a_chat_session_wholly_kept_is_not_asked_again_when_the_run_is_resumed(command):
    command.installation.answer_with[WHO_APPROVES] = [KeyboardInterrupt]
    with pytest.raises(KeyboardInterrupt):
        command.ask()

    command.resume()

    assert command.installation.asked == [("session-3", WHO_APPROVES)]
    assert [(line["id"], line["session_id"]) for line in command.lines()] == [
        ("C01", "session-1"),
        ("C02", "session-1"),
        ("C03", "session-1"),
        ("C04", "session-3"),
    ]
    assert [line["record_missing"] for line in command.lines()] == [False] * 4
    assert command.lines("asked_again.jsonl") == []


def test_a_chat_session_whose_later_questions_were_left_out_is_wholly_kept_and_not_asked_again_when_resumed(command):
    command.installation.answer_with[WHICH_DAY] = ["broken", "broken"]
    command.installation.answer_with[WHO_APPROVES] = [KeyboardInterrupt]
    with pytest.raises(KeyboardInterrupt):
        command.ask()

    command.resume()

    assert command.installation.asked == [("session-4", WHO_APPROVES)]
    assert [(line["id"], line["outcome"]) for line in command.lines()] == [
        ("C01", "answered"),
        ("C02", "error"),
        ("C03", "left_out"),
        ("C04", "answered"),
    ]
    assert command.summary()["left_out"] == [{"id": "C03", "repetition": 1, "session": "releases", "failed": "C02"}]


def test_a_chat_session_interrupted_while_asked_again_after_a_failure_has_one_more_attempt_when_resumed(command):
    command.installation.answer_with[WHICH_DAY] = ["broken", KeyboardInterrupt, "broken", "broken"]
    with pytest.raises(KeyboardInterrupt):
        command.ask()

    assert command.resume() == 0

    # Asked whole once more, as an interruption is no failure; the question failing again, the one after it is left
    # out and the chat session is asked no further time.
    assert command.installation.asked == [
        ("session-3", HOW_OFTEN),
        ("session-3", WHICH_DAY),
        ("session-4", WHO_APPROVES),
    ]
    assert [(line["id"], line["outcome"]) for line in command.lines()] == [
        ("C01", "answered"),
        ("C02", "error"),
        ("C03", "left_out"),
        ("C04", "answered"),
    ]
    assert [(line["id"], line["session_id"], line["asked_again"]) for line in command.lines("asked_again.jsonl")] == [
        ("C01", "session-1", "failed"),
        ("C02", "session-1", "failed"),
        ("C01", "session-2", "interrupted"),
    ]
    assert command.summary()["left_out"] == [{"id": "C03", "repetition": 1, "session": "releases", "failed": "C02"}]


def test_a_chat_session_whose_last_question_failed_as_the_run_was_interrupted_is_asked_again_once_when_resumed(command):
    command.installation.answer_with[WHO_DECIDES] = ["broken"]
    # Interrupted once the failed answer was kept, before its chat session was asked again.
    command.ask_interrupted_as_it_says("C03 #1: error")
    assert [(line["id"], line["outcome"]) for line in command.lines()] == [
        ("C01", "answered"),
        ("C02", "answered"),
        ("C03", "error"),
    ]
    assert command.lines("asked_again.jsonl") == []

    assert command.resume() == 0

    assert command.installation.asked == [
        ("session-2", HOW_OFTEN),
        ("session-2", WHICH_DAY),
        ("session-2", WHO_DECIDES),
        ("session-3", WHO_APPROVES),
    ]
    assert [(line["id"], line["session_id"], line["end"]) for line in command.lines()] == [
        ("C01", "session-2", "answered"),
        ("C02", "session-2", "answered"),
        ("C03", "session-2", "answered"),
        ("C04", "session-3", "answered"),
    ]
    assert [(line["id"], line["session_id"], line["asked_again"]) for line in command.lines("asked_again.jsonl")] == [
        ("C01", "session-1", "failed"),
        ("C02", "session-1", "failed"),
        ("C03", "session-1", "failed"),
    ]
    # Answer memory was emptied before the repetition of each run, so before the second attempt too.
    assert command.installation.statements() == ["DELETE FROM answer_memory"] * 2


def test_a_chat_session_whose_question_failed_as_the_run_was_interrupted_and_fails_again_when_resumed_is_left_out(
    command,
):
    command.installation.answer_with[WHICH_DAY] = ["broken", "broken", "broken"]
    command.ask_interrupted_as_it_says("C02 #1: error")

    assert command.resume() == 0

    # The attempt before the interruption was its first: it is asked again once, not twice.
    assert command.installation.asked == [
        ("session-2", HOW_OFTEN),
        ("session-2", WHICH_DAY),
        ("session-3", WHO_APPROVES),
    ]
    assert [(line["id"], line["outcome"]) for line in command.lines()] == [
        ("C01", "answered"),
        ("C02", "error"),
        ("C03", "left_out"),
        ("C04", "answered"),
    ]
    assert [(line["id"], line["session_id"], line["asked_again"]) for line in command.lines("asked_again.jsonl")] == [
        ("C01", "session-1", "failed"),
        ("C02", "session-1", "failed"),
    ]


def test_a_chat_session_that_failed_again_as_the_run_was_interrupted_is_left_out_and_not_asked_when_resumed(command):
    command.installation.answer_with[WHICH_DAY] = ["broken", "broken", "broken"]
    # Interrupted once the second attempt's failed answer was kept, before the question after it was kept as left out.
    command.ask_interrupted_as_it_says("C02 #1: error", nth=2)
    assert [(line["id"], line["outcome"]) for line in command.lines()] == [("C01", "answered"), ("C02", "error")]

    assert command.resume() == 0

    assert command.installation.asked == [("session-3", WHO_APPROVES)]
    assert [(line["id"], line.get("session_id"), line["outcome"]) for line in command.lines()] == [
        ("C01", "session-2", "answered"),
        ("C02", "session-2", "error"),
        ("C03", None, "left_out"),
        ("C04", "session-3", "answered"),
    ]
    assert command.summary()["left_out"] == [{"id": "C03", "repetition": 1, "session": "releases", "failed": "C02"}]
    assert [(line["id"], line["session_id"], line["asked_again"]) for line in command.lines("asked_again.jsonl")] == [
        ("C01", "session-1", "failed"),
        ("C02", "session-1", "failed"),
    ]


def test_passages_and_sentences_given_read_each_answer_of_a_chat_session_of_several_questions_as_they_read_any_answer(
    command, monkeypatch
):
    command.installation.found = [{"passage_id": "passage-1"}]
    command.installation.answer_with[WHICH_DAY] = ["reranking", "reranking"]
    command.ask()
    read, rebuilt = [], []

    def texts(requests, runner):
        read.extend(requests)
        return {"database_account": "wiki_api", "texts": {}, "errors": {}}

    def rebuilds(requests, runner, numbers):
        rebuilt.extend(requests)
        return {"database_account": "wiki_api", "rebuilt": {}, "errors": {}}

    monkeypatch.setattr(measuring, "obtain", texts)
    monkeypatch.setattr(sentences_given, "obtain", rebuilds)

    assert main(["passages", "--folder", str(command.folder), "--api-python", "the API container's python"]) == 0
    assert main(["sentences-given", "--folder", str(command.folder), "--api-python", "the API container's python"]) == 0

    # One reading for each answer the wiki accepted, by its own key, in its chat session of the wiki; none for the
    # question left out.
    assert read == [
        {"key": "C01#1", "asker_id": "user-1", "session_id": "session-2", "passage_ids": ["passage-1"]},
        {"key": "C02#1", "asker_id": "user-1", "session_id": "session-2", "passage_ids": ["passage-1"]},
        {"key": "C04#1", "asker_id": "user-1", "session_id": "session-3", "passage_ids": ["passage-1"]},
    ]
    assert [(asked["key"], asked["question"], asked["session_id"]) for asked in rebuilt] == [
        ("C01#1", HOW_OFTEN, "session-2"),
        ("C02#1", WHICH_DAY, "session-2"),
        ("C04#1", WHO_APPROVES, "session-3"),
    ]
    assert (command.folder / "passages.json").exists() and (command.folder / "sentences_given.json").exists()


def test_the_runtimes_models_are_asked_over_tls_checked_by_the_internal_authority(monkeypatch, capsys):
    """The command `ask` reads the local runtime's models by, as given when none is named: the runtime answers the
    API container at https://ollama alone, its certificate checked by the internal authority's (docs/adr/0030)."""
    import shlex
    import ssl
    import urllib.request

    from evaluation.harness.asking import DEFAULT_OLLAMA_TAGS

    *command, code = shlex.split(DEFAULT_OLLAMA_TAGS)
    assert command[-5:] == ["exec", "-T", "api", "python", "-c"]
    asked = {}

    class Answer:
        def read(self):
            return b'{"models": []}'

    def urlopen(address, context=None):
        asked["address"], asked["context"] = address, context
        return Answer()

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(ssl, "create_default_context", lambda cafile=None: ("checked by", cafile))
    exec(code, {})
    assert asked == {"address": "https://ollama/api/tags", "context": ("checked by", "/run/secrets/internal_ca")}
    assert capsys.readouterr().out == '{"models": []}\n'
