"""The wiki-wide settings and the two limits of a run, set as a system administrator and kept in the run's folder with
the commit and where each model ran: the commands `settings` and `ask` through the harness's entry point, against an
invented installation and invented container commands."""

import json
import subprocess
import sys
import tomllib
from pathlib import Path

import httpx
import pytest

from evaluation.harness import __main__ as harness
from evaluation.harness import asking, in_force, search_index_rebuild
from evaluation.harness.api import Wiki
from evaluation.harness.fixture import load_fixture

FIXTURE = load_fixture(harness.EVALUATION / "fixture" / "fixture.toml")
ADMINISTRATOR = "admin@kestrava.example"
PASSWORD = "the first system administrator's password"
ASSISTANT = {"chat_exchanges_sent": 3, "sentences_given": 10, "neighbours_each_side": 0, "prompt_max_tokens": 16500}
INDEXING = {"most_waiting_versions": 100, "passage_size_tokens": 500, "passage_overlap_tokens": 50}
# Every other group of wiki-wide settings of the administration page, by the name a run's folder gives it: where it
# is read, and what the invented installation holds there.
ONLY_READ = {
    "usage_limits": (
        "/admin/usage-limits", {"questions_per_minute": 20, "user_daily_tokens": 200000, "hub_daily_tokens": 2000000},
    ),
    "request_limit": ("/admin/request-limit", {"per_minute": 300}),
    "attachment_limits": (
        "/admin/attachment-limits", {"largest_attachment_mb": 25, "largest_unpacked_attachment_mb": 200},
    ),
    "question_records_period": ("/admin/question-records-period", {"kept_days": 30}),
    "period_of_restoring": ("/admin/period-of-restoring", {"restorable_days": 30}),
    "link_lifetimes": ("/admin/link-lifetimes", {"invitation_hours": 72, "reset_link_hours": 1}),
    "link_interval": ("/admin/link-interval", {"minutes": 1}),
    "sessions": ("/admin/sessions", {"idle_minutes": 30, "lifetime_hours": 12}),
    "two_step_sign_in": (
        "/admin/two-step-sign-in", {"requirement": {"required": False}, "remembered_browser_days": 30},
    ),
    "lockout": (
        "/admin/lockout",
        {"failed_sign_ins": 5, "window_minutes": 15, "lockout_minutes": 15, "unlock_links_per_lockout": 3},
    ),
    "password_rule": ("/admin/password-rule", {"shortest": 12, "longest": 128}),
    "mail": (
        "/admin/mail",
        {"host": "mail", "port": 1025, "tls": "none", "username": None, "password_set": False, "timeout_seconds": 10,
         "sender": "wiki@kestrava.example"},
    ),
}
AS_READ = {group: held for group, (_, held) in ONLY_READ.items()}
RERANKING = "BAAI/bge-reranker-v2-m3"
CHECKING = "MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7"


class Installation:
    """Just enough of a wiki for a system administrator to set it up for a run: the two groups of wiki-wide settings
    a run names a setting of, each read and set as a whole, every other group, which a run only reads, and the two
    limits, each kept with its model."""

    def __init__(self):
        self.groups = {"/admin/assistant": dict(ASSISTANT), "/admin/indexing-settings": dict(INDEXING)}
        self.only_read = {path: dict(held) for path, held in ONLY_READ.values()}
        self.limits = {"relevance": 0.5, "checking": 0.5}
        # Path -> the sentence the next change sent there is refused with, as the wiki refuses a value out of bounds.
        self.refusals = {}
        # Every change taken: who made it, where and what was sent.
        self.changes = []
        # The path of a group that takes one change and refuses every change after it.
        self.refuses_once_changed = None
        # The one hub's models as its hub administrator is shown them, and the question record of each chat session.
        self.hub_models = {
            "answering_model": {"provider": "ollama", "name": "qwen3:8b", "installation_default": True},
            "embedding_model": {"provider": "ollama", "name": "bge-m3"},
            "models": [{"provider": "ollama", "name": "qwen3:8b", "location": "on_premises"}],
        }
        self.records = []
        # Whether nothing answers at the installation's address.
        self.unreachable = False
        # The indexing settings each rebuild of the search index was started under.
        self.rebuilds = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.unreachable:
            raise httpx.ConnectError("All connection attempts failed", request=request)
        path, method = request.url.path.removeprefix("/api"), request.method
        who = request.headers.get("cookie", "").removeprefix("session=")
        if (method, path) == ("POST", "/auth/token"):
            form = dict(pair.split("=") for pair in request.content.decode().split("&"))
            if form["password"].replace("+", " ").replace("%27", "'") != PASSWORD:
                return httpx.Response(401, json={"detail": "Incorrect email or password."})
            email = form["username"].replace("%40", "@")
            return httpx.Response(200, json={}, headers={"set-cookie": f"session={email}; Path=/"})
        if not path.startswith("/admin/"):
            return self.asked(method, path, who, request)
        assert who == ADMINISTRATOR, f"{method} {path} by {who or 'nobody'}"
        if method == "GET" and path in self.groups | self.only_read:
            return httpx.Response(200, json=(self.groups | self.only_read)[path])
        if (method, path) == ("POST", "/admin/reindex"):
            assert not self.records, "a rebuild was started after a question was asked"
            self.rebuilds.append(dict(self.groups["/admin/indexing-settings"]))
            return httpx.Response(202, json={"versions": 412})
        if (method, path) == ("GET", "/admin/indexing"):
            # The rebuild's work is done at once: no hub has a rebuild left.
            hub = {"id": "hub-1", "name": "H1", "rebuild": None, "without_embedding_model": False, "delay_reasons": []}
            return httpx.Response(200, json={"hubs": [hub], "delayed_too_long": False, "delay_notice_minutes": 15})
        sent = json.loads(request.content)
        if method == "PUT" and path in self.refusals:
            return httpx.Response(422, json={"detail": [{"msg": self.refusals.pop(path)}]})
        if method == "PUT" and path == self.refuses_once_changed and any(at == path for _, at, _ in self.changes):
            return httpx.Response(503, json={"detail": "The wiki cannot keep this now."})
        if method == "PUT" and path == "/admin/indexing-settings" and (sentence := overlap_refused(sent)):
            return httpx.Response(422, json={"detail": [{"msg": sentence}]})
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

    def asked(self, method: str, path: str, who: str, request: httpx.Request) -> httpx.Response:
        """What a hub administrator and an asker need of the one hub: its models, chat sessions, an answer streamed
        as the API streams it, and the question records an asker exports with their own data."""
        if (method, path) == ("GET", "/ai-notice"):
            return httpx.Response(200, json={"version": 3, "kept_days": 30, "acknowledged": True})
        if (method, path) == ("PATCH", "/hubs/hub-1/models"):
            return httpx.Response(200, json=self.hub_models)
        if (method, path) == ("POST", "/chat/sessions"):
            self.records.append({"session_id": f"session-{len(self.records) + 1}", "asker": who})
            return httpx.Response(201, json={"id": self.records[-1]["session_id"]})
        if method == "POST" and path.startswith("/chat/sessions/"):
            self.records[-1] |= {
                "id": f"record-{len(self.records)}",
                "question": json.loads(request.content)["content"],
                "answer": "We release every two weeks [1].",
                "end": "answered",
                "provider": self.hub_models["answering_model"]["provider"],
                "model": self.hub_models["answering_model"]["name"],
                "reranking_model": RERANKING,
                "checking_model": CHECKING,
            }
            quote = {"number": 1, "content": "We release every two weeks.", "title": "Releases", "version": 3}
            sentence = {"content": "We release every two weeks [1].", "quote_numbers": [1], "quotes": [quote]}
            events = [{"type": "sentence", **sentence}, {"type": "done", "message_id": "message", "grounded": True}]
            body = "".join(f"data: {json.dumps(event)}\n\n" for event in events)
            return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
        if (method, path) == ("GET", "/auth/me"):
            return httpx.Response(200, json={"id": "asker", "email": who})
        if (method, path) == ("GET", "/users/asker/personal-data"):
            mine = [record for record in self.records if record["asker"] == who]
            return httpx.Response(200, json={"question_records": mine})
        raise AssertionError(f"{method} {path}")

    def providers(self) -> list[dict]:
        def model(name, purpose, limit=None):
            return {"name": name, "purpose": purpose, "default": True, "limit": limit}

        return [
            {"name": "ollama", "models": [model("qwen3:8b", "answering"), model("bge-m3", "embedding")]},
            {"name": "reranking", "models": [model(RERANKING, "reranking", self.limits["relevance"])]},
            {"name": "checking", "models": [model(CHECKING, "verification", self.limits["checking"])]},
        ]


def overlap_refused(indexing: dict) -> str | None:
    """The sentence the wiki refuses a group of indexing settings with for its passage overlap, as its rule is today
    (a whole number from 0 to 500, smaller than the passage size); nothing for one it takes."""
    overlap = indexing["passage_overlap_tokens"]
    if not (isinstance(overlap, int) and 0 <= overlap <= 500):
        return "The tokens of the overlap must be a whole number from 0 to 500."
    if overlap >= indexing["passage_size_tokens"]:
        return "The overlap must be smaller than the passage size."
    return None


@pytest.fixture
def installation(monkeypatch) -> Installation:
    """The invented installation every command of the test reaches, its first system administrator's password in the
    environment as a run without attendance has it."""
    installation = Installation()

    def wiki_of(args, **kwargs) -> Wiki:
        transport = httpx.MockTransport(installation)
        return Wiki("https://wiki.test/api", transport=transport, per_minute=60_000, sleep=lambda s: None)

    monkeypatch.setattr(in_force, "wiki_of", wiki_of)
    monkeypatch.setattr(asking, "wiki_of", wiki_of)
    monkeypatch.setattr(search_index_rebuild, "wiki_of", wiki_of)
    # Its database holds no rebuild that failed, whenever psql counts them.
    monkeypatch.setattr(search_index_rebuild, "run_psql", lambda statement, psql: "0\n")
    monkeypatch.setenv("WIKI_EVAL_ADMIN_PASSWORD", PASSWORD)
    return installation


class Containers:
    """The commands a run gives to containers and to this computer, each an invented one that prints what the test
    says; psql keeps the statements it is given."""

    def __init__(self, folder):
        self.folder = folder
        self.given = folder / "statements.txt"
        self.prints = {
            "--environment": "WIKI_PUBLIC_URL=https://localhost\nPATH=/usr/bin\n",
            "--ollama-tags": json.dumps({"models": [{"name": "qwen3:8b", "digest": "5f0a"}]}),
            "--ollama-ps": (
                "NAME             ID              SIZE      PROCESSOR    CONTEXT    UNTIL\n"
                "qwen3:8b         500a1f067a9f    6.0 GB    100% GPU     8192       4 minutes from now\n"
                "bge-m3:latest    790764642607    1.2 GB    100% CPU     4096       4 minutes from now\n"
            ),
            # Another program of this computer holds memory of the GPU too, started with a key of its own.
            "--gpu-processes": (
                "/usr/bin/ollama runner --model /root/.ollama/models/blobs/sha256-6f96 --port 40001\n"
                "/usr/bin/dictation service --access-key 5ecr3t\n"
                f"text-embeddings-router --model-id /data/{RERANKING} \n"
            ),
            "--processes": (
                "COMMAND\n"
                "/sbin/init\n"
                "/usr/bin/dictation service --access-key 5ecr3t\n"
                f"text-embeddings-router --model-id /data/{RERANKING}\n"
                f"text-embeddings-router --model-id /data/{CHECKING}\n"
            ),
        }
        # The options whose command fails, with what it says.
        self.fails = {}

    def options(self) -> list[str]:
        given = []
        for option, text in self.prints.items():
            script = self.folder / f"{option.strip('-')}.py"
            ending = f"sys.exit({self.fails[option]!r})" if option in self.fails else f"sys.stdout.write({text!r})"
            script.write_text(f"import sys\n{ending}\n", encoding="utf-8")
            given += [option, f'"{sys.executable}" "{script}"']
        psql = self.folder / "psql.py"
        keeps = f"print(sys.argv[-1], file=open({str(self.given)!r}, 'a', encoding='utf-8'))"
        psql.write_text(f"import sys\n{keeps}\n", encoding="utf-8")
        return [*given, "--psql", f'"{sys.executable}" "{psql}" -c']

    def statements(self) -> list[str]:
        return self.given.read_text(encoding="utf-8").splitlines() if self.given.exists() else []


def asked(tmp_path, containers: Containers, *more: str, model: str = "default") -> tuple[int, dict]:
    """A run of one question of H1, twice, by `model` (the installation's local default model unless given), through
    the `ask` command with the load's folder and the run folders under `tmp_path`: its exit code and its run.toml,
    with the run's folder."""
    load = tmp_path / "load"
    load.mkdir()
    (load / "passwords.toml").write_text(
        "".join(f"[{json.dumps(account.login)}]\npassword = {json.dumps(PASSWORD)}\n" for account in FIXTURE.accounts),
        encoding="utf-8",
    )
    (load / "identifiers.json").write_text(json.dumps({"hubs": {"H1": "hub-1"}}), encoding="utf-8")
    questions = tmp_path / "questions.toml"
    question = '[[questions]]\nid = "Q01"\nhub = "H1"\nquestion = "How often do we release?"\n'
    questions.write_text(question, encoding="utf-8")

    code = harness.main(
        ["ask", "--run", "B1local", "--load", str(load), "--questions", str(questions), "--model", model,
         "--repetitions", "2", "--questions-per-minute", "60000", "--runs", str(tmp_path / "runs"),
         *containers.options(), *more]
    )

    if not (tmp_path / "runs").exists():
        return code, {}
    (folder,) = (tmp_path / "runs").iterdir()
    return code, {"folder": folder, **tomllib.loads((folder / "run.toml").read_text(encoding="utf-8"))}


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
    # Every group of wiki-wide settings as then in force: the two a run names a setting of, and every other as read.
    assert written["wiki_wide_settings"] == {
        "assistant": {**ASSISTANT, "sentences_given": 12},
        "indexing": {**INDEXING, "passage_overlap_tokens": 0},
        **AS_READ,
    }
    assert written["limits"] == {
        "relevance": {"limit": 0.31, "provider": "reranking", "model": RERANKING},
        "checking": {"limit": 0.62, "provider": "checking", "model": CHECKING},
    }


def test_the_value_each_named_setting_had_before_the_run_set_it_is_written_beside_the_value_it_has_after(
    tmp_path, installation
):
    out = tmp_path / "in_force.json"

    code = harness.main(
        ["settings", "--setting", "passage_overlap_tokens=0", "--setting", "sentences_given=10",
         "--relevance-limit", "0.31", "--checking-limit", "0.62", "--out", str(out)]
    )

    assert code == 0
    written = json.loads(out.read_text(encoding="utf-8"))
    # A setting named with the value it already had is written too: the run named it, and it did not change.
    assert written["named_settings_before"] == {"passage_overlap_tokens": 50, "sentences_given": 10}
    assert written["named_settings"] == {"passage_overlap_tokens": 0, "sentences_given": 10}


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


def test_a_setting_of_a_group_a_run_only_reads_is_not_set_and_stops_the_run(tmp_path, installation, capsys):
    out = tmp_path / "in_force.json"

    code = harness.main(
        ["settings", "--setting", "user_daily_tokens=5000000", "--relevance-limit", "0.31", "--checking-limit", "0.62",
         "--out", str(out)]
    )

    assert code == 1
    assert installation.changes == [] and not out.exists()
    assert installation.only_read["/admin/usage-limits"]["user_daily_tokens"] == 200000
    assert "user_daily_tokens is a wiki-wide setting of usage_limits" in capsys.readouterr().err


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
        ["settings", "--setting", "sentences_given=51", "--setting", "passage_overlap_tokens=0",
         "--relevance-limit", "0.31", "--checking-limit", "0.62", "--out", str(out)]
    )

    assert code == 1
    assert not out.exists()
    assert sentence in capsys.readouterr().err
    # Whichever value is refused, no wiki-wide setting stays changed: no version is indexed under an overlap of a run
    # that asked nothing.
    assert installation.groups == {"/admin/assistant": ASSISTANT, "/admin/indexing-settings": INDEXING}


@pytest.mark.parametrize(
    ("overlap", "sentence"),
    [
        ("501", "The tokens of the overlap must be a whole number from 0 to 500."),
        ("-1", "The tokens of the overlap must be a whole number from 0 to 500."),
        ("12.5", "The tokens of the overlap must be a whole number from 0 to 500."),
        ("500", "The overlap must be smaller than the passage size."),
    ],
)
def test_an_overlap_outside_its_bounds_or_not_smaller_than_the_passage_size_is_refused_before_anything_is_changed(
    tmp_path, installation, capsys, overlap, sentence
):
    out = tmp_path / "in_force.json"

    code = harness.main(
        ["settings", "--setting", "sentences_given=12", "--setting", f"passage_overlap_tokens={overlap}",
         "--relevance-limit", "0.31", "--checking-limit", "0.62", "--out", str(out)]
    )

    assert code == 1
    # Neither the other setting the run names nor a limit was entered before the refusal.
    assert installation.changes == [] and not out.exists()
    assert installation.groups == {"/admin/assistant": ASSISTANT, "/admin/indexing-settings": INDEXING}
    assert installation.limits == {"relevance": 0.5, "checking": 0.5}
    refusal = capsys.readouterr().err
    assert sentence in refusal and "left in force" not in refusal


@pytest.mark.parametrize("limit", ["1.5", "-0.1", "nan"])
def test_a_limit_that_is_no_number_from_0_to_1_stops_the_run_before_anything_is_changed(
    tmp_path, installation, capsys, limit
):
    out = tmp_path / "in_force.json"

    code = harness.main(
        ["settings", "--setting", "sentences_given=12", "--relevance-limit", "0.31", f"--checking-limit={limit}",
         "--out", str(out)]
    )

    assert code == 1
    assert installation.changes == [] and not out.exists()
    assert installation.groups["/admin/assistant"] == ASSISTANT
    assert f"The checking limit is a number from 0 to 1, not {limit}" in capsys.readouterr().err


def test_a_refusal_after_a_change_puts_the_settings_changed_before_it_back_and_names_a_limit_left_in_force(
    tmp_path, installation, capsys
):
    installation.refusals["/admin/limits/checking"] = "The limit cannot be kept."

    code = harness.main(
        ["settings", "--setting", "sentences_given=12", "--setting", "passage_overlap_tokens=0",
         "--relevance-limit", "0.31", "--checking-limit", "0.62", "--out", str(tmp_path / "in_force.json")]
    )

    assert code == 1
    assert installation.groups == {"/admin/assistant": ASSISTANT, "/admin/indexing-settings": INDEXING}
    refusal = capsys.readouterr().err
    assert "The limit cannot be kept." in refusal
    assert (
        "Put back as it was before the run: passage_overlap_tokens = 50 (indexing); sentences_given = 10 (assistant)"
    ) in refusal
    # A limit is not read before it is entered: the one entered stays, and every run enters its own two.
    assert installation.limits["relevance"] == 0.31
    assert "Changed before that and left in force: the relevance limit = 0.31" in refusal


def test_an_indexing_setting_changed_before_a_refused_setting_of_the_assistant_is_put_back(
    tmp_path, installation, capsys
):
    installation.refusals["/admin/assistant"] = "The sentences given must be a whole number from 1 to 50."

    code = harness.main(
        ["settings", "--setting", "sentences_given=51", "--setting", "passage_overlap_tokens=0",
         "--relevance-limit", "0.31", "--checking-limit", "0.62", "--out", str(tmp_path / "in_force.json")]
    )

    assert code == 1
    assert installation.groups["/admin/indexing-settings"] == INDEXING
    assert installation.limits == {"relevance": 0.5, "checking": 0.5}
    refusal = capsys.readouterr().err
    assert "Put back as it was before the run: passage_overlap_tokens = 50 (indexing)" in refusal
    assert "left in force" not in refusal


def test_a_setting_that_cannot_be_put_back_after_a_refusal_is_named_as_left_in_force(tmp_path, installation, capsys):
    installation.refusals["/admin/assistant"] = "The sentences given must be a whole number from 1 to 50."
    installation.refuses_once_changed = "/admin/indexing-settings"

    code = harness.main(
        ["settings", "--setting", "sentences_given=51", "--setting", "passage_overlap_tokens=0",
         "--relevance-limit", "0.31", "--checking-limit", "0.62", "--out", str(tmp_path / "in_force.json")]
    )

    assert code == 1
    assert installation.groups["/admin/indexing-settings"]["passage_overlap_tokens"] == 0
    refusal = capsys.readouterr().err
    assert "Changed before that and left in force: passage_overlap_tokens = 0 (indexing)" in refusal
    assert "could not be put back" in refusal and "Put back as it was" not in refusal


def test_a_refusal_before_any_change_names_nothing_as_left_in_force(tmp_path, installation, capsys):
    installation.refusals["/admin/assistant"] = "The sentences given must be a whole number from 1 to 50."

    code = harness.main(
        ["settings", "--setting", "sentences_given=51", "--relevance-limit", "0.31", "--checking-limit", "0.62",
         "--out", str(tmp_path / "in_force.json")]
    )

    assert code == 1
    assert installation.changes == []
    assert "left in force" not in capsys.readouterr().err


def test_a_wiki_that_cannot_be_reached_stops_the_run_with_a_sentence_saying_so(tmp_path, installation, capsys):
    installation.unreachable = True
    out = tmp_path / "in_force.json"

    code = harness.main(["settings", "--relevance-limit", "0.31", "--checking-limit", "0.62", "--out", str(out)])

    assert code == 1
    assert not out.exists()
    refusal = capsys.readouterr().err
    assert refusal.startswith("The run stopped: ") and "the wiki could not be reached" in refusal
    assert "All connection attempts failed" in refusal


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


# The run's folder -----------------------------------------------------------------------------------------------------


def test_a_run_sets_its_settings_and_limits_and_its_folder_holds_them_the_commit_and_where_each_model_ran(
    tmp_path, installation, monkeypatch
):
    monkeypatch.setattr(harness, "commit", lambda: "abc1234")
    set_for_the_run = tmp_path / "in_force.json"
    containers = Containers(tmp_path)

    set_code = harness.main(
        ["settings", "--setting", "sentences_given=12", "--setting", "passage_overlap_tokens=0",
         "--relevance-limit", "0.31", "--checking-limit", "0.62", "--out", str(set_for_the_run)]
    )
    code, run = asked(tmp_path, containers, "--in-force", str(set_for_the_run))

    assert (set_code, code) == (0, 0)
    # What the wiki holds is what the run named, one setting of the assistant and one of indexing, and its limits.
    assert installation.groups["/admin/assistant"]["sentences_given"] == 12
    assert installation.groups["/admin/indexing-settings"]["passage_overlap_tokens"] == 0
    assert installation.limits == {"relevance": 0.31, "checking": 0.62}
    assert run["folder"].name.startswith("B1local_abc1234_") and run["commit"] == "abc1234"
    assert run["named_settings"] == {"sentences_given": 12, "passage_overlap_tokens": 0}
    # What the run changed, with the value each setting had before it.
    assert run["named_settings_before"] == {"sentences_given": 10, "passage_overlap_tokens": 50}
    assert set(run["wiki_wide_settings"]) == {"assistant", "indexing", *ONLY_READ}
    assert run["wiki_wide_settings"]["assistant"] == {**ASSISTANT, "sentences_given": 12}
    assert run["wiki_wide_settings"]["indexing"] == {**INDEXING, "passage_overlap_tokens": 0}
    # The usage limits decide which questions of a run are refused.
    assert run["wiki_wide_settings"]["usage_limits"] == {
        "questions_per_minute": 20, "user_daily_tokens": 200000, "hub_daily_tokens": 2000000,
    }
    assert run["limits"] == {
        "relevance": {"limit": 0.31, "provider": "reranking", "model": RERANKING},
        "checking": {"limit": 0.62, "provider": "checking", "model": CHECKING},
    }
    # A run not asked for a rebuild of the search index: none was started, and its folder speaks of none and no check.
    assert installation.rebuilds == [] and not {"rebuild", "expected_quotes_checks"} & set(run)
    assert run["where_models_ran"] == [
        {"purpose": "answering", "model": "qwen3:8b", "ran_on": "GPU", "as_listed": "100% GPU"},
        {"purpose": "embedding", "model": "bge-m3", "ran_on": "processor", "as_listed": "100% CPU"},
        {"purpose": "reranking", "model": RERANKING, "ran_on": "GPU"},
        {"purpose": "checking", "model": CHECKING, "ran_on": "processor"},
    ]
    # As today: answer memory emptied before each of the two repetitions.
    assert containers.statements() == ["DELETE FROM answer_memory"] * 2


def test_a_run_sets_the_neighbours_to_each_side_as_any_wiki_wide_setting_and_its_folder_holds_them_for_the_rebuild(
    tmp_path, installation, monkeypatch
):
    monkeypatch.setattr(harness, "commit", lambda: "abc1234")
    set_for_the_run = tmp_path / "in_force.json"

    set_code = harness.main(
        ["settings", "--setting", "neighbours_each_side=2", "--relevance-limit", "0.31", "--checking-limit", "0.62",
         "--out", str(set_for_the_run)]
    )
    code, run = asked(tmp_path, Containers(tmp_path), "--in-force", str(set_for_the_run))

    assert (set_code, code) == (0, 0)
    # Set by its name as a system administrator, in the assistant's group sent whole.
    assert [(who, path, sent) for who, path, sent in installation.changes if path == "/admin/assistant"] == [
        (ADMINISTRATOR, "/admin/assistant", {**ASSISTANT, "neighbours_each_side": 2})
    ]
    assert (run["named_settings"], run["named_settings_before"]) == (
        {"neighbours_each_side": 2},
        {"neighbours_each_side": 0},
    )
    assert run["wiki_wide_settings"]["assistant"] == {**ASSISTANT, "neighbours_each_side": 2}


def test_neighbours_out_of_their_bounds_stop_the_run_with_the_wikis_sentence_before_anything_is_asked(
    tmp_path, installation, capsys
):
    sentence = "The neighbours to each side must be a whole number from 0 to 3."
    installation.refusals["/admin/assistant"] = sentence
    out = tmp_path / "in_force.json"

    code = harness.main(
        ["settings", "--setting", "neighbours_each_side=4", "--relevance-limit", "0.31", "--checking-limit", "0.62",
         "--out", str(out)]
    )

    assert code == 1
    assert sentence in capsys.readouterr().err
    assert installation.groups["/admin/assistant"] == ASSISTANT and not out.exists()


RELEASES = "00000000-0000-0000-0000-000000000001"
# A question file whose one answerable question has two expected quotes for its key element, and the passages the
# installation stores of the page it names once they are cut anew: one of the two is a sentence of them still.
CHECKED = """
[[questions]]
id = "Q01"
covered = true
source = "P1-01"
key_elements = ["every two weeks"]
evidence = ["every two weeks"]
expected_quotes = [["We release every two weeks.", "Releases: We release every two weeks."]]
"""
CUT_ANEW = [{"item": "P1-01", "texts": ["Welcome. We release every two weeks.", "Ask the release manager."]}]


CUT_OTHERWISE = [{"item": "P1-01", "texts": ["Welcome. We release", "every two weeks."]}]


def expected_quotes_checked(tmp_path, set_for_the_run, stored: list[dict] = CUT_ANEW, questions="checked.toml") -> int:
    """The check of the expected quotes of `CHECKED`, as the question file `questions`, against the passages `stored`,
    read by an invented psql, told to the file `settings --out` wrote: its exit code."""
    load = tmp_path / "load-checked"
    load.mkdir(exist_ok=True)
    (load / "identifiers.json").write_text(json.dumps({"items": {"P1-01": {"page_id": RELEASES}}}), encoding="utf-8")
    (tmp_path / questions).write_text(CHECKED, encoding="utf-8")
    psql = tmp_path / "passages.py"
    psql.write_text(f"print({json.dumps(stored)!r})\n", encoding="utf-8")
    return harness.main(
        ["expected-quotes", "--load", str(load), "--questions", str(tmp_path / questions), "--check",
         "--in-force", str(set_for_the_run), "--psql", f'"{sys.executable}" "{psql}"']
    )


def test_a_run_with_a_rebuild_keeps_the_overlap_before_and_after_when_the_rebuilds_work_was_done_and_the_check(
    tmp_path, installation
):
    set_for_the_run = tmp_path / "in_force.json"

    set_code = harness.main(
        ["settings", "--setting", "passage_overlap_tokens=0", "--relevance-limit", "0.31", "--checking-limit", "0.62",
         "--out", str(set_for_the_run)]
    )
    rebuilt_code = harness.main(["rebuild-search-index", "--in-force", str(set_for_the_run)])
    checked_code = expected_quotes_checked(tmp_path, set_for_the_run)
    code, run = asked(tmp_path, Containers(tmp_path), "--in-force", str(set_for_the_run))

    assert (set_code, rebuilt_code, checked_code, code) == (0, 0, 0, 0)
    # The rebuild was started with the run's passage overlap in force, and before any question of the run.
    assert installation.rebuilds == [{**INDEXING, "passage_overlap_tokens": 0}]
    assert len(installation.records) == 2
    assert (run["named_settings_before"], run["named_settings"]) == (
        {"passage_overlap_tokens": 50}, {"passage_overlap_tokens": 0},
    )
    assert set(run["rebuild"]) == {
        "commit", "uncommitted_outside_evaluation", "started_at", "versions", "work_done_at", "versions_not_rebuilt",
    }
    assert (run["rebuild"]["versions"], run["rebuild"]["versions_not_rebuilt"]) == (412, 0)
    assert run["in_force_at"] <= run["rebuild"]["started_at"] <= run["rebuild"]["work_done_at"] <= run["started"]
    (check,) = run["expected_quotes_checks"]
    assert (check["passed"], check["refused"]) == (True, [])
    assert check["questions"] == str(tmp_path / "checked.toml")
    assert check["noted"] == [
        "Q01: 'Releases: We release every two weeks.' is no sentence of the current version of P1-01"
    ]
    assert run["rebuild"]["work_done_at"] <= check["checked_at"] <= run["started"]


def test_the_check_of_the_expected_quotes_fails_after_a_rebuild_that_cut_their_sentences_otherwise(
    tmp_path, installation, capsys
):
    set_for_the_run = tmp_path / "in_force.json"
    harness.main(["settings", "--relevance-limit", "0.31", "--checking-limit", "0.62", "--out", str(set_for_the_run)])
    harness.main(["rebuild-search-index", "--in-force", str(set_for_the_run)])
    capsys.readouterr()

    code = expected_quotes_checked(tmp_path, set_for_the_run, CUT_OTHERWISE)

    # The command of a run stops at a check that ends so; what the check found is listed.
    assert code == 1
    assert capsys.readouterr().err.splitlines() == [
        "Q01: none of the expected quotes of key element 1 ('every two weeks') is a sentence of the current version "
        "of P1-01: 'We release every two weeks.', 'Releases: We release every two weeks.'"
    ]
    (check,) = json.loads(set_for_the_run.read_text(encoding="utf-8"))["expected_quotes_checks"]
    assert check["passed"] is False


def rebuilt_for_a_run(tmp_path):
    """The file of what is in force for a run that set its limits and rebuilt the search index."""
    file = tmp_path / "in_force.json"
    assert harness.main(["settings", "--relevance-limit", "0.31", "--checking-limit", "0.62", "--out", str(file)]) == 0
    assert harness.main(["rebuild-search-index", "--in-force", str(file)]) == 0
    return file


def test_the_checks_of_two_question_files_are_kept_each_by_its_file_and_a_failed_one_is_not_replaced_by_another(
    tmp_path, installation
):
    set_for_the_run = rebuilt_for_a_run(tmp_path)

    codes = [
        expected_quotes_checked(tmp_path, set_for_the_run, CUT_OTHERWISE, questions="frozen.toml"),
        expected_quotes_checked(tmp_path, set_for_the_run, questions="development.toml"),
    ]

    assert codes == [1, 0]
    checks = json.loads(set_for_the_run.read_text(encoding="utf-8"))["expected_quotes_checks"]
    assert [(check["questions"], check["passed"]) for check in checks] == [
        (str(tmp_path / "frozen.toml"), False), (str(tmp_path / "development.toml"), True),
    ]

    # The same file checked again, once the new cut of its evidence is added: its own result alone is replaced.
    again = expected_quotes_checked(tmp_path, set_for_the_run, questions="frozen.toml")

    checks = json.loads(set_for_the_run.read_text(encoding="utf-8"))["expected_quotes_checks"]
    assert again == 0
    assert [(check["questions"], check["passed"]) for check in checks] == [
        (str(tmp_path / "frozen.toml"), True), (str(tmp_path / "development.toml"), True),
    ]


def test_nothing_is_asked_under_a_file_that_says_a_check_of_the_expected_quotes_failed(
    tmp_path, installation, capsys
):
    set_for_the_run = rebuilt_for_a_run(tmp_path)
    expected_quotes_checked(tmp_path, set_for_the_run, CUT_OTHERWISE, questions="frozen.toml")
    expected_quotes_checked(tmp_path, set_for_the_run, questions="development.toml")
    capsys.readouterr()

    code, run = asked(tmp_path, Containers(tmp_path), "--in-force", str(set_for_the_run))

    # No run folder is made, and no chat session.
    assert (code, run) == (1, {})
    assert installation.records == []
    refusal = capsys.readouterr().err
    assert "frozen.toml" in refusal and "the check of the expected quotes" in refusal
    assert "development.toml" not in refusal


def git(checkout: Path, *arguments: str) -> str:
    """What git prints of `arguments` in `checkout`, whatever this computer's own settings of git are."""
    author = ["-c", "user.name=The thesis author", "-c", "user.email=author@kestrava.example"]
    done = subprocess.run(
        ["git", *author, "-c", "commit.gpgsign=false", *arguments], cwd=checkout, capture_output=True, text=True,
        check=True,
    )
    return done.stdout.strip()


def committed(checkout: Path, file: str, text: str) -> str:
    """`text` as `file` of the checkout, committed: the commit the harness then runs on."""
    (checkout / file).parent.mkdir(parents=True, exist_ok=True)
    (checkout / file).write_text(text, encoding="utf-8")
    git(checkout, "add", file)
    git(checkout, "commit", "--quiet", "--message", f"{file} written")
    return harness.commit()


@pytest.fixture
def checkout(tmp_path, monkeypatch) -> Path:
    """The checkout the harness runs on, in place of this repository: a file of the wiki, by which an installation
    cuts passages, and a question file, at one commit."""
    root = tmp_path / "checkout"
    root.mkdir()
    git(root, "init", "--quiet")
    monkeypatch.setattr(harness, "ROOT", root)
    committed(root, "course_work/passages.py", "OVERLAP = 50\n")
    committed(root, "evaluation/questions/questions.toml", CHECKED)
    return root


def test_a_run_repeated_after_its_check_failed_takes_the_rebuild_over_and_its_folder_says_what_was_changed_for_it(
    tmp_path, installation, checkout
):
    # The run that rebuilt set the passage overlap from 50 to 0, and stopped at its check: nothing was asked.
    rebuilt_at = harness.commit()
    kept_by_the_first = set_for_a_run(tmp_path / "in_force_B1.json", "passage_overlap_tokens=0")
    assert harness.main(["rebuild-search-index", "--in-force", str(kept_by_the_first)]) == 0
    assert expected_quotes_checked(tmp_path, kept_by_the_first, CUT_OTHERWISE) == 1
    # The run repeated once the new cut of the same evidence is in its question file, which is another commit: the
    # overlap is 0 already.
    with_the_new_cut = CHECKED.replace('"We release every two weeks."', '"We release every two weeks.", "We release"')
    repeated_at = committed(checkout, "evaluation/questions/questions.toml", with_the_new_cut)
    set_for_the_run = set_for_a_run(tmp_path / "in_force_B1b.json", "passage_overlap_tokens=0")

    taken_code = harness.main(
        ["rebuild-search-index", "--in-force", str(set_for_the_run), "--taken-from", str(kept_by_the_first)]
    )
    checked_code = expected_quotes_checked(tmp_path, set_for_the_run)
    code, run = asked(tmp_path, Containers(tmp_path), "--in-force", str(set_for_the_run))

    assert (taken_code, checked_code, code) == (0, 0, 0)
    # One rebuild in all, and the folder says when its work was done and that the overlap was 50 before it.
    assert len(installation.rebuilds) == 1
    first = json.loads(kept_by_the_first.read_text(encoding="utf-8"))
    assert run["named_settings_before"] == {"passage_overlap_tokens": 0}
    assert run["rebuild"]["work_done_at"] == first["rebuild"]["work_done_at"]
    assert run["rebuild"]["taken_over_from"] == {
        "in_force_at": first["in_force_at"],
        "named_settings": {"passage_overlap_tokens": 0},
        "named_settings_before": {"passage_overlap_tokens": 50},
    }
    # It says the commit the passages were cut at and the commit of the run that was asked from them.
    assert rebuilt_at != repeated_at
    assert (run["rebuild"]["commit"], run["rebuild"]["taken_over_at_commit"], run["commit"]) == (
        rebuilt_at, repeated_at, repeated_at,
    )
    assert [check["passed"] for check in run["expected_quotes_checks"]] == [True]


@pytest.mark.parametrize(
    ("rebuild", "said"),
    [
        ({"started_at": "2026-12-13T20:00:05Z", "versions": 412}, "its work was not waited for to its end"),
        (
            {"started_at": "2026-12-13T20:00:05Z", "versions": 412, "work_done_at": "2026-12-13T20:09:00Z",
             "versions_not_rebuilt": 2},
            "the rebuild of 2 versions failed",
        ),
        (
            {"started_at": "2026-12-13T20:00:05Z", "versions": 412, "work_done_at": "2026-12-13T20:09:00Z"},
            "the versions whose rebuild failed could not be counted",
        ),
    ],
)
def test_nothing_is_asked_under_a_file_that_says_the_rebuild_was_not_done_failed_for_a_version_or_was_not_counted(
    tmp_path, installation, capsys, rebuild, said
):
    set_for_the_run = set_for_a_run(tmp_path / "in_force.json")
    in_force.told(set_for_the_run, rebuild=rebuild)

    code, run = asked(tmp_path, Containers(tmp_path), "--in-force", str(set_for_the_run))

    assert (code, run) == (1, {})
    assert installation.records == []
    assert said in capsys.readouterr().err


def test_a_run_that_names_no_file_of_what_is_in_force_is_asked_as_before_and_still_says_where_its_models_ran(
    tmp_path, installation
):
    code, run = asked(tmp_path, Containers(tmp_path))

    assert code == 0
    assert not {"named_settings", "wiki_wide_settings", "limits"} & set(run)
    assert [model["ran_on"] for model in run["where_models_ran"]] == ["GPU", "processor", "GPU", "processor"]
    assert installation.changes == []


def test_a_file_that_settings_did_not_write_stops_the_run_before_anything_is_asked(tmp_path, installation, capsys):
    not_written = tmp_path / "in_force.json"
    not_written.write_text(json.dumps({"limits": {}}), encoding="utf-8")

    code, run = asked(tmp_path, Containers(tmp_path), "--in-force", str(not_written))

    # No run folder is made, and no chat session.
    assert (code, run) == (1, {})
    assert installation.records == []
    assert "is not a file `settings --out` wrote" in capsys.readouterr().err


def test_a_cloud_answering_model_is_written_as_run_at_its_cloud_provider(tmp_path, installation):
    sonnet = {"provider": "anthropic", "name": "claude-sonnet-5-5"}
    installation.hub_models |= {
        "answering_model": {**sonnet, "installation_default": False},
        "models": [{**sonnet, "location": "cloud"}],
    }

    code, run = asked(tmp_path, Containers(tmp_path), model="anthropic/claude-sonnet-5-5")

    assert code == 0
    assert run["where_models_ran"][:2] == [
        {"purpose": "answering", "model": "claude-sonnet-5-5", "ran_on": "cloud provider"},
        {"purpose": "embedding", "model": "bge-m3", "ran_on": "processor", "as_listed": "100% CPU"},
    ]


def test_a_model_shared_between_the_gpu_and_the_processor_or_not_loaded_is_written_as_the_runtime_lists_it(
    tmp_path, installation
):
    containers = Containers(tmp_path)
    containers.prints["--ollama-ps"] = (
        "NAME        ID              SIZE      PROCESSOR          CONTEXT    UNTIL\n"
        "qwen3:8b    500a1f067a9f    7.9 GB    41%/59% CPU/GPU    8192       4 minutes from now\n"
    )

    code, run = asked(tmp_path, containers)

    assert code == 0
    assert run["where_models_ran"][:2] == [
        {"purpose": "answering", "model": "qwen3:8b", "ran_on": "GPU and processor", "as_listed": "41%/59% CPU/GPU"},
        {"purpose": "embedding", "model": "bge-m3", "ran_on": "not known",
         "note": "the local model runtime did not list it as loaded when the run ended"},
    ]


def test_a_command_that_cannot_say_where_models_ran_leaves_them_not_known_and_does_not_fail_the_run(
    tmp_path, installation
):
    containers = Containers(tmp_path)
    containers.fails = {"--ollama-ps": "no such service: ollama", "--gpu-processes": "NVIDIA-SMI has failed"}

    code, run = asked(tmp_path, containers)

    assert code == 0
    assert [(model["purpose"], model["ran_on"]) for model in run["where_models_ran"]] == [
        ("answering", "not known"), ("embedding", "not known"), ("reranking", "not known"), ("checking", "not known"),
    ]
    assert "no such service: ollama" in run["where_models_ran"][0]["note"]
    assert "NVIDIA-SMI has failed" in run["where_models_ran"][3]["note"]


def test_a_command_this_computer_does_not_have_leaves_its_models_not_known_too(tmp_path, installation):
    code, run = asked(tmp_path, Containers(tmp_path), "--gpu-processes", "a-program-this-computer-does-not-have")

    assert code == 0
    assert [model["ran_on"] for model in run["where_models_ran"]] == ["GPU", "processor", "not known", "not known"]
    assert "a-program-this-computer-does-not-have" in run["where_models_ran"][2]["note"]


@pytest.mark.parametrize("command", ["", "   ", "sh -c 'nvidia-smi"])
def test_a_command_that_is_none_or_cannot_be_read_as_one_leaves_its_models_not_known_too(
    tmp_path, installation, command
):
    code, run = asked(tmp_path, Containers(tmp_path), f"--gpu-processes={command}")

    assert code == 0
    assert [model["ran_on"] for model in run["where_models_ran"]] == ["GPU", "processor", "not known", "not known"]


def test_a_command_line_that_is_not_text_does_not_fail_the_run_whose_questions_are_all_asked(tmp_path, installation):
    # A process's command line may hold any bytes.
    script = tmp_path / "bytes.py"
    lines = b"/usr/bin/\xff\xfe service\n" + f"text-embeddings-router --model-id /data/{RERANKING}\n".encode()
    script.write_text(f"import sys\nsys.stdout.buffer.write({lines!r})\n", encoding="utf-8")

    code, run = asked(tmp_path, Containers(tmp_path), "--gpu-processes", f'"{sys.executable}" "{script}"')

    assert code == 0
    assert [model["ran_on"] for model in run["where_models_ran"]] == ["GPU", "processor", "GPU", "processor"]


def test_a_reranking_or_checking_model_ran_on_the_processor_only_when_a_process_of_this_computer_is_named_with_it(
    tmp_path, installation
):
    containers = Containers(tmp_path)
    # The checking model's service runs elsewhere, or under another name than the question records give the model.
    containers.prints["--processes"] = f"COMMAND\n/sbin/init\ntext-embeddings-router --model-id /data/{RERANKING}\n"

    code, run = asked(tmp_path, containers)

    assert code == 0
    assert run["where_models_ran"][2:] == [
        {"purpose": "reranking", "model": RERANKING, "ran_on": "GPU"},
        {"purpose": "checking", "model": CHECKING, "ran_on": "not known",
         "note": "no process of this computer is started with its name"},
    ]


def test_processes_that_cannot_be_listed_leave_a_model_no_gpu_process_names_not_known(tmp_path, installation):
    containers = Containers(tmp_path)
    containers.fails = {"--processes": "ps: unknown option"}

    code, run = asked(tmp_path, containers)

    assert code == 0
    assert [model["ran_on"] for model in run["where_models_ran"]] == ["GPU", "processor", "GPU", "not known"]
    assert "ps: unknown option" in run["where_models_ran"][3]["note"]


def test_the_runs_folder_keeps_what_the_commands_printed_of_its_models_and_of_other_programs_only_the_name(
    tmp_path, installation
):
    containers = Containers(tmp_path)

    _, run = asked(tmp_path, containers)

    assert (run["folder"] / "ollama_ps.txt").read_text(encoding="utf-8") == containers.prints["--ollama-ps"]
    # Of a process that is none of the run's reranking or checking model, the program alone: never its arguments.
    assert (run["folder"] / "gpu_processes.txt").read_text(encoding="utf-8") == (
        f"/usr/bin/ollama\n/usr/bin/dictation\ntext-embeddings-router --model-id /data/{RERANKING} \n"
    )
    # Of every process of this computer, only those of the run's reranking and checking model.
    assert (run["folder"] / "model_processes.txt").read_text(encoding="utf-8") == (
        f"text-embeddings-router --model-id /data/{RERANKING}\ntext-embeddings-router --model-id /data/{CHECKING}\n"
    )
    assert "5ecr3t" not in "".join(file.read_text(encoding="utf-8") for file in run["folder"].iterdir())


# A run gone on with ---------------------------------------------------------------------------------------------------


def set_for_a_run(file, *settings: str, relevance: str = "0.31", checking: str = "0.62"):
    """The file `settings` writes once it set `settings` and the two limits on the installation."""
    named = [argument for setting in settings for argument in ("--setting", setting)]
    arguments = [*named, "--relevance-limit", relevance, "--checking-limit", checking, "--out", str(file)]
    assert harness.main(["settings", *arguments]) == 0
    return file


def interrupted(tmp_path, containers: Containers, *more: str) -> dict:
    """A run of two repetitions whose second answer was not kept, as one stopped before it: its run.toml and folder."""
    code, run = asked(tmp_path, containers, *more)
    assert code == 0
    answers = run["folder"] / "answers.jsonl"
    first, _ = answers.read_text(encoding="utf-8").splitlines()
    answers.write_text(first + "\n", encoding="utf-8")
    return run


def resumed(run: dict, containers: Containers, *more: str) -> tuple[int, dict, int]:
    """The run gone on with through `ask --resume`: the exit code, its run.toml then and how many answers it keeps."""
    code = harness.main(["ask", "--resume", str(run["folder"]), *containers.options(), *more])
    kept = (run["folder"] / "answers.jsonl").read_text(encoding="utf-8").splitlines()
    return code, tomllib.loads((run["folder"] / "run.toml").read_text(encoding="utf-8")), len(kept)


@pytest.fixture
def one_commit(monkeypatch):
    """A run is gone on with only at the commit it was asked at."""
    monkeypatch.setattr(harness, "commit", lambda: "abc1234")


@pytest.mark.parametrize(
    ("now", "differs"),
    [
        ({"settings": ["sentences_given=20"]}, "wiki_wide_settings.assistant.sentences_given: 12 then, 20 now"),
        ({"settings": ["sentences_given=12"], "checking": "0.1"}, "limits.checking.limit: 0.62 then, 0.1 now"),
    ],
)
def test_a_run_is_not_gone_on_with_under_other_settings_or_limits_than_its_folder_says_were_in_force(
    tmp_path, installation, one_commit, capsys, now, differs
):
    containers = Containers(tmp_path)
    then = set_for_a_run(tmp_path / "then.json", "sentences_given=12")
    run = interrupted(tmp_path, containers, "--in-force", str(then))
    set_now = set_for_a_run(tmp_path / "now.json", *now["settings"], checking=now.get("checking", "0.62"))

    code, described, answers = resumed(run, containers, "--in-force", str(set_now))

    # Nothing more is asked, and the folder says what it said.
    assert (code, answers) == (1, 1)
    assert (described["wiki_wide_settings"], described["limits"]) == (run["wiki_wide_settings"], run["limits"])
    assert "resumed" not in described
    assert differs in capsys.readouterr().err


def test_a_run_is_gone_on_with_once_its_settings_and_limits_are_set_again_as_its_folder_says(
    tmp_path, installation, one_commit
):
    containers = Containers(tmp_path)
    then = set_for_a_run(tmp_path / "then.json", "sentences_given=12")
    run = interrupted(tmp_path, containers, "--in-force", str(then))
    # Another run changed the installation in between; this run's settings and limits are set again before it goes on.
    set_for_a_run(tmp_path / "another.json", "sentences_given=20", relevance="0.9")
    again = set_for_a_run(tmp_path / "again.json", "sentences_given=12")

    code, described, answers = resumed(run, containers, "--in-force", str(again))

    assert (code, answers) == (0, 2)
    assert (described["wiki_wide_settings"], described["limits"]) == (run["wiki_wide_settings"], run["limits"])
    assert len(described["resumed"]) == 1


def test_a_run_whose_folder_says_what_was_in_force_is_not_gone_on_with_unless_told_what_is_in_force_now(
    tmp_path, installation, one_commit, capsys
):
    containers = Containers(tmp_path)
    run = interrupted(tmp_path, containers, "--in-force", str(set_for_a_run(tmp_path / "then.json")))

    code, _, answers = resumed(run, containers)

    assert (code, answers) == (1, 1)
    assert "--in-force is needed" in capsys.readouterr().err


def test_a_run_whose_folder_says_nothing_of_what_was_in_force_is_gone_on_with_as_before(
    tmp_path, installation, one_commit
):
    containers = Containers(tmp_path)
    run = interrupted(tmp_path, containers)

    code, described, answers = resumed(run, containers)

    assert (code, answers) == (0, 2)
    assert not {"named_settings", "wiki_wide_settings", "limits"} & set(described)


def test_a_run_is_not_gone_on_with_given_a_file_written_before_its_last_start(
    tmp_path, installation, one_commit, capsys
):
    containers = Containers(tmp_path)
    then = set_for_a_run(tmp_path / "then.json", "sentences_given=12")
    run = interrupted(tmp_path, containers, "--in-force", str(then))
    # The file of then is kept, as written before the run started; another run sets other settings since.
    written = json.loads(then.read_text(encoding="utf-8"))
    then.write_text(json.dumps(written | {"in_force_at": "2026-01-01T09:00:00Z"}), encoding="utf-8")
    set_for_a_run(tmp_path / "another.json", "sentences_given=20", checking="0.1")

    code, described, answers = resumed(run, containers, "--in-force", str(then))

    assert (code, answers) == (1, 1)
    assert "resumed" not in described
    assert "was written before" in capsys.readouterr().err


def test_a_run_whose_folder_says_nothing_of_what_was_in_force_is_not_gone_on_with_given_a_file_to_compare(
    tmp_path, installation, one_commit, capsys
):
    containers = Containers(tmp_path)
    run = interrupted(tmp_path, containers)
    now = set_for_a_run(tmp_path / "now.json")

    code, described, answers = resumed(run, containers, "--in-force", str(now))

    assert (code, answers) == (1, 1)
    assert "resumed" not in described
    err = capsys.readouterr().err
    assert "does not say which wiki-wide settings and limits were in force" in err
    assert "then," not in err


def test_a_run_gone_on_with_keeps_where_a_model_ran_when_it_cannot_be_told_anew(tmp_path, installation, one_commit):
    containers = Containers(tmp_path)
    run = interrupted(tmp_path, containers)
    listed_then = containers.prints["--ollama-ps"]
    # By now the answering model alone is loaded, and the processes that hold memory of the GPU cannot be listed.
    containers.prints["--ollama-ps"] = (
        "NAME        ID              SIZE      PROCESSOR          CONTEXT    UNTIL\n"
        "qwen3:8b    500a1f067a9f    7.9 GB    41%/59% CPU/GPU    8192       4 minutes from now\n"
    )
    containers.fails = {"--gpu-processes": "NVIDIA-SMI has failed"}

    code, described, answers = resumed(run, containers)

    assert (code, answers) == (0, 2)
    assert described["where_models_ran"] == [
        {"purpose": "answering", "model": "qwen3:8b", "ran_on": "GPU and processor", "as_listed": "41%/59% CPU/GPU"},
        *run["where_models_ran"][1:],
    ]
    # What was printed then is kept, and what is printed now after it.
    assert (run["folder"] / "ollama_ps.txt").read_text(encoding="utf-8") == (
        listed_then + containers.prints["--ollama-ps"]
    )
