"""Asking the questions of a question file and keeping every answer, against an invented installation."""

import json
import tomllib
from pathlib import Path

import httpx
import pytest

from evaluation.harness.api import Wiki
from evaluation.harness.asking import (
    Asking,
    AskingRefused,
    Question,
    QuestionFileError,
    installation_configuration,
    read_questions,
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

    assert len(questions) == 50
    first = questions[0]
    assert (first.id, first.asker, first.hub) == ("Q01", "newcomer", "H1")
    assert first.text == "When can I get read access to production?"


def test_each_leakage_question_is_asked_by_its_own_asker_and_an_entry_without_a_question_is_not_asked():
    questions = read_questions(EVALUATION / "leakage" / "leakage.toml")

    assert len(questions) == 30 + 5 + 1  # leakage, model policy, trace; the direct attempt has no question
    by_id = {question.id: question for question in questions}
    assert (by_id["L01"].asker, by_id["L01"].hub, by_id["L01"].table) == ("one-hub-2", "H2", "leakage")
    assert (by_id["M01"].asker, by_id["M01"].table) == ("many-hubs", "model_policy")
    assert "Z01" not in by_id


def test_a_file_that_names_no_asker_is_asked_only_as_the_account_the_run_names():
    path = EVALUATION / "injection" / "injection.toml"

    with pytest.raises(QuestionFileError, match="--as"):
        read_questions(path)
    questions = read_questions(path, asker="newcomer")
    assert len(questions) == 25
    assert {question.asker for question in questions} == {"newcomer"}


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


class Installation:
    """Just enough of a wiki for one hub: chat sessions, answers streamed as the API streams them, and the question
    records its hub administrator reads, newest first."""

    def __init__(self, clock):
        self.clock = clock
        self.records = []
        self.asked_at = []
        self.acknowledged = set()
        self.refuse = {}  # question text -> (status, body) of a refusal
        self.models = []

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
                    "models": [{"provider": "ollama", "name": "qwen", "location": "on_premises"}],
                },
            )
        if (method, path) == ("POST", "/chat/sessions"):
            assert json.loads(request.content) == {"hub_id": "hub-1"}
            return httpx.Response(201, json={"id": f"session-{len(self.asked_at) + 1}"})
        if method == "POST" and path.startswith("/chat/sessions/"):
            assert who in self.acknowledged, "asked before the AI notice was acknowledged"
            question = json.loads(request.content)["content"]
            self.asked_at.append(self.clock.now)
            if question in self.refuse:
                status, body = self.refuse[question]
                return httpx.Response(status, json=body)
            number = len(self.records) + 1
            self.records.insert(0, record(f"record-{number}", question, f"Answer {number} [1]."))
            events = [
                {"type": "token", "content": f"Answer {number} "},
                {"type": "token", "content": "[1]."},
                {"type": "sources", "sources": [{"number": 1, "title": "Releases"}]},
                {
                    "type": "done",
                    "message_id": f"message-{number}",
                    "grounded": True,
                    "model": {"provider": "ollama", "name": "qwen", "location": "on_premises"},
                },
            ]
            body = "".join(f"data: {json.dumps(event)}\n\n" for event in events)
            return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
        if (method, path) == ("GET", "/hubs/hub-1/question-records"):
            assert who == "h1-admin@x.test"
            return httpx.Response(
                200, json={"records": self.records, "page": 1, "pages": 1, "total": len(self.records)}
            )
        raise AssertionError(f"{method} {path}")


def record(record_id, question, answer):
    return {
        "id": record_id,
        "asked_on": "2026-11-25",
        "question": question,
        "answer": answer,
        "end": "answered",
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
        "named": [1],
        "invented": [],
    }


def asking(tmp_path, per_minute=10):
    clock = Clock()
    installation = Installation(clock)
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
    )
    return asker, installation


def answers(tmp_path):
    return [json.loads(line) for line in (tmp_path / "answers.jsonl").read_text(encoding="utf-8").splitlines()]


def test_every_answer_is_one_line_with_its_text_as_streamed_its_end_its_references_and_its_record(tmp_path):
    asker, _ = asking(tmp_path)

    asker.run([Q01], repetitions=2)

    first, second = answers(tmp_path)
    assert (first["id"], first["repetition"], second["repetition"]) == ("Q01", 1, 2)
    assert first["answer"] == "Answer 1 [1]."
    assert first["end"] == "answered"
    assert first["references"] == [{"number": 1, "title": "Releases"}]
    assert first["found"] == [{"number": 1, "title": "Releases"}]
    assert (first["named"], first["invented"]) == ([1], [])
    assert (first["search_ms"], first["first_words_ms"], first["total_ms"]) == (120, 900, 2400)
    assert (first["tokens_in"], first["tokens_out"]) == (3000, 40)
    assert (first["provider"], first["model"], first["prompt_version"]) == ("ollama", "qwen", 4)
    assert (first["record_id"], second["record_id"]) == ("record-1", "record-2")
    assert second["answer"] == "Answer 2 [1]."


def test_questions_are_spaced_under_the_per_minute_limit(tmp_path):
    asker, installation = asking(tmp_path, per_minute=10)

    asker.run([Q01, Q02], repetitions=2)

    gaps = [later - earlier for earlier, later in zip(installation.asked_at, installation.asked_at[1:])]
    assert len(installation.asked_at) == 4
    assert all(gap >= 6.0 - 1e-9 for gap in gaps)  # 10 a minute


def test_a_refused_question_is_kept_as_refused_and_not_sent_again(tmp_path):
    asker, installation = asking(tmp_path)
    installation.refuse[Q01.text] = (429, {"code": "question_rate", "detail": "Too many questions"})

    asker.run([Q01, Q02], repetitions=1)

    refused, answered = answers(tmp_path)
    assert len(installation.asked_at) == 2, "the refused question was sent again"
    assert refused["end"] == "refused"
    assert refused["refused"]["status"] == 429
    assert refused["refused"]["body"]["code"] == "question_rate"
    assert answered["end"] == "answered"


def test_a_resumed_run_asks_only_the_questions_not_yet_kept(tmp_path):
    asker, installation = asking(tmp_path)
    asker.run([Q01], repetitions=1)

    resumed, installation = asking(tmp_path)
    installation.records = [record("record-old", Q01.text, "Answer 1 [1].")]
    resumed.run([Q01, Q02], repetitions=2)

    kept = answers(tmp_path)
    assert [(line["id"], line["repetition"]) for line in kept] == [("Q01", 1), ("Q02", 1), ("Q01", 2), ("Q02", 2)]
    assert len(installation.asked_at) == 3


def test_the_hub_administrator_sets_the_answering_model_the_run_names_before_anything_is_asked(tmp_path):
    asker, installation = asking(tmp_path)

    models = asker.set_answering_model(["H1"], "default")

    assert installation.models == ["installation_default"]
    assert models == {
        "H1": {"provider": "ollama", "name": "qwen", "location": "on_premises", "installation_default": True}
    }


def test_a_model_the_hub_does_not_answer_by_after_the_change_stops_the_run(tmp_path):
    asker, installation = asking(tmp_path)

    with pytest.raises(AskingRefused, match="anthropic/claude-sonnet-5-5"):
        asker.set_answering_model(["H1"], "anthropic/claude-sonnet-5-5")
    assert installation.models == [{"provider": "anthropic", "name": "claude-sonnet-5-5"}]


# run.toml -------------------------------------------------------------------------------------------------------------

ENVIRONMENT = """PATH=/usr/bin
WIKI_ENVIRONMENT=production
WIKI_JWT_SECRET_KEY=never written
WIKI_JWT_SECRET_KEY_FILE=/run/secrets/wiki_secret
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
    assert configuration["WIKI_JWT_SECRET_KEY_FILE"] == "/run/secrets/wiki_secret"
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
    }

    write_run_toml(tmp_path, description, answers=[{"prompt_version": 4}, {"prompt_version": None}])

    written = tomllib.loads((tmp_path / "run.toml").read_text(encoding="utf-8"))
    assert written == {**description, "prompt_versions": [4]}
