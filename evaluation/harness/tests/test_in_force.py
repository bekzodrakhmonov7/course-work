"""The wiki-wide settings and the two limits of a run, set as a system administrator and kept in the run's folder with
the commit and where each model ran: the commands `settings` and `ask` through the harness's entry point, against an
invented installation and invented container commands."""

import json
import sys
import tomllib

import httpx
import pytest

from evaluation.harness import __main__ as harness
from evaluation.harness import in_force
from evaluation.harness.api import Wiki

ADMINISTRATOR = "admin@kestrava.example"
PASSWORD = "the first system administrator's password"
ASSISTANT = {"chat_exchanges_sent": 3, "sentences_given": 10, "prompt_max_tokens": 16500}
INDEXING = {"most_waiting_versions": 100, "passage_size_tokens": 500, "passage_overlap_tokens": 50}
RERANKING = "BAAI/bge-reranker-v2-m3"
CHECKING = "MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7"


class Installation:
    """Just enough of a wiki for a system administrator to set it up for a run: the two groups of wiki-wide settings,
    each read and set as a whole, and the two limits, each kept with its model."""

    def __init__(self):
        self.groups = {"/admin/assistant": dict(ASSISTANT), "/admin/indexing-settings": dict(INDEXING)}
        self.limits = {"relevance": 0.5, "checking": 0.5}
        # Path -> the sentence the next change sent there is refused with, as the wiki refuses a value out of bounds.
        self.refusals = {}
        # Every change taken: who made it, where and what was sent.
        self.changes = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path, method = request.url.path.removeprefix("/api"), request.method
        who = request.headers.get("cookie", "").removeprefix("session=")
        if (method, path) == ("POST", "/auth/token"):
            form = dict(pair.split("=") for pair in request.content.decode().split("&"))
            if form["password"].replace("+", " ").replace("%27", "'") != PASSWORD:
                return httpx.Response(401, json={"detail": "Incorrect email or password."})
            email = form["username"].replace("%40", "@")
            return httpx.Response(200, json={}, headers={"set-cookie": f"session={email}; Path=/"})
        assert who == ADMINISTRATOR, f"{method} {path} by {who or 'nobody'}"
        if method == "GET" and path in self.groups:
            return httpx.Response(200, json=self.groups[path])
        sent = json.loads(request.content)
        if method == "PUT" and path in self.refusals:
            return httpx.Response(422, json={"detail": [{"msg": self.refusals.pop(path)}]})
        if method == "PUT" and path in self.groups:
            if missing := sorted(set(self.groups[path]) - set(sent)):
                return httpx.Response(422, json={"detail": [{"msg": "Field required", "loc": ["body", missing[0]]}]})
            # A name the wiki does not know is dropped without a word, as its schema drops it.
            self.groups[path] = {name: sent[name] for name in self.groups[path]}
            self.changes.append((who, path, sent))
            return httpx.Response(200, json=self.groups[path])
        if method == "PUT" and path.startswith("/admin/limits/"):
            self.limits[path.rsplit("/", 1)[1]] = sent["limit"]
            self.changes.append((who, path, sent))
            return httpx.Response(200, json=self.providers())
        raise AssertionError(f"{method} {path}")

    def providers(self) -> list[dict]:
        def model(name, purpose, limit=None):
            return {"name": name, "purpose": purpose, "default": True, "limit": limit}

        return [
            {"name": "ollama", "models": [model("qwen3:8b", "answering"), model("bge-m3", "embedding")]},
            {"name": "reranking", "models": [model(RERANKING, "reranking", self.limits["relevance"])]},
            {"name": "checking", "models": [model(CHECKING, "verification", self.limits["checking"])]},
        ]


@pytest.fixture
def installation(monkeypatch) -> Installation:
    """The invented installation every command of the test reaches, its first system administrator's password in the
    environment as a run without attendance has it."""
    installation = Installation()

    def wiki_of(args, **kwargs) -> Wiki:
        return Wiki(
            "https://wiki.test/api", transport=httpx.MockTransport(installation), per_minute=60_000, sleep=lambda s: None
        )

    monkeypatch.setattr(in_force, "wiki_of", wiki_of)
    monkeypatch.setenv("WIKI_EVAL_ADMIN_PASSWORD", PASSWORD)
    return installation


def test_the_settings_named_for_a_run_and_its_two_limits_are_set_as_a_system_administrator_and_written_as_in_force(
    tmp_path, installation
):
    out = tmp_path / "in_force.json"

    code = harness.main(
        ["settings", "--setting", "sentences_given=12", "--setting", "passage_overlap_tokens=0",
         "--relevance-limit", "0.31", "--checking-limit", "0.62", "--out", str(out)]
    )

    assert code == 0
    assert {who for who, _, _ in installation.changes} == {ADMINISTRATOR}
    # Each group is sent whole, the setting named for the run changed in it; each limit by its own route.
    assert {path: sent for _, path, sent in installation.changes} == {
        "/admin/assistant": {**ASSISTANT, "sentences_given": 12},
        "/admin/indexing-settings": {**INDEXING, "passage_overlap_tokens": 0},
        "/admin/limits/relevance": {"limit": 0.31},
        "/admin/limits/checking": {"limit": 0.62},
    }
    written = json.loads(out.read_text(encoding="utf-8"))
    assert written["named_settings"] == {"sentences_given": 12, "passage_overlap_tokens": 0}
    assert written["wiki_wide_settings"] == {
        "assistant": {**ASSISTANT, "sentences_given": 12},
        "indexing": {**INDEXING, "passage_overlap_tokens": 0},
    }
    assert written["limits"] == {
        "relevance": {"limit": 0.31, "provider": "reranking", "model": RERANKING},
        "checking": {"limit": 0.62, "provider": "checking", "model": CHECKING},
    }


def test_a_setting_a_later_candidate_adds_is_set_by_its_name_with_no_change_of_the_command(tmp_path, installation):
    installation.groups["/admin/assistant"] |= {"neighbours_to_each_side": 0, "reranked_with_heading_path": False}

    code = harness.main(
        ["settings", "--setting", "neighbours_to_each_side=2", "--setting", "reranked_with_heading_path=true",
         "--relevance-limit", "0.5", "--checking-limit", "0.5", "--out", str(tmp_path / "in_force.json")]
    )

    assert code == 0
    assert installation.groups["/admin/assistant"] == {
        **ASSISTANT, "neighbours_to_each_side": 2, "reranked_with_heading_path": True,
    }


def test_a_name_no_group_of_wiki_wide_settings_holds_stops_the_run_before_anything_is_changed(
    tmp_path, installation, capsys
):
    out = tmp_path / "in_force.json"

    code = harness.main(
        ["settings", "--setting", "sentences_given=12", "--setting", "sentences_givn=12",
         "--relevance-limit", "0.31", "--checking-limit", "0.62", "--out", str(out)]
    )

    assert code == 1
    assert installation.changes == []
    assert not out.exists()
    refusal = capsys.readouterr().err
    assert "sentences_givn" in refusal and "passage_overlap_tokens" in refusal


@pytest.mark.parametrize(
    ("refused_at", "sentence"),
    [
        ("/admin/assistant", "The sentences given must be a whole number from 1 to 50."),
        ("/admin/indexing-settings", "The overlap must be smaller than the passage size."),
        ("/admin/limits/checking", "Input should be a number from 0 to 1"),
    ],
)
def test_a_value_the_wiki_refuses_stops_the_run_with_the_wikis_sentence_and_nothing_is_written_as_in_force(
    tmp_path, installation, capsys, refused_at, sentence
):
    installation.refusals[refused_at] = sentence
    out = tmp_path / "in_force.json"

    code = harness.main(
        ["settings", "--setting", "sentences_given=51", "--setting", "passage_overlap_tokens=500",
         "--relevance-limit", "0.31", "--checking-limit", "1.5", "--out", str(out)]
    )

    assert code == 1
    assert not out.exists()
    assert sentence in capsys.readouterr().err


@pytest.mark.parametrize(
    "entries", [["sentences_given"], ["sentences_given="], ["sentences_given=12", "sentences_given=14"]]
)
def test_a_setting_given_without_its_value_or_twice_is_refused_before_the_wiki_is_reached(
    tmp_path, installation, capsys, entries
):
    named = [argument for entry in entries for argument in ("--setting", entry)]

    code = harness.main(
        ["settings", *named, "--relevance-limit", "0.31", "--checking-limit", "0.62", "--out", str(tmp_path / "f.json")]
    )

    assert code == 1
    assert installation.changes == []
    assert "sentences_given" in capsys.readouterr().err


def test_a_system_administrator_who_cannot_sign_in_stops_the_run(tmp_path, installation, monkeypatch, capsys):
    monkeypatch.setenv("WIKI_EVAL_ADMIN_PASSWORD", "another password")
    out = tmp_path / "in_force.json"

    code = harness.main(["settings", "--relevance-limit", "0.31", "--checking-limit", "0.62", "--out", str(out)])

    assert code == 1
    assert installation.changes == [] and not out.exists()
    assert "Incorrect email or password." in capsys.readouterr().err
