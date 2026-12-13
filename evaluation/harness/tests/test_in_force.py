"""The wiki-wide settings and the two limits of a run, set as a system administrator and kept in the run's folder with
the commit and where each model ran: the commands `settings` and `ask` through the harness's entry point, against an
invented installation and invented container commands."""

import json
import sys
import tomllib

import httpx
import pytest

from evaluation.harness import __main__ as harness
from evaluation.harness import asking, in_force
from evaluation.harness.api import Wiki
from evaluation.harness.fixture import load_fixture

FIXTURE = load_fixture(harness.EVALUATION / "fixture" / "fixture.toml")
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
        # The one hub's models as its hub administrator is shown them, and the question record of each chat session.
        self.hub_models = {
            "answering_model": {"provider": "ollama", "name": "qwen3:8b", "installation_default": True},
            "embedding_model": {"provider": "ollama", "name": "bge-m3"},
            "models": [{"provider": "ollama", "name": "qwen3:8b", "location": "on_premises"}],
        }
        self.records = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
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
            "--gpu-processes": (
                "/usr/bin/ollama runner --model /root/.ollama/models/blobs/sha256-6f96 --port 40001\n"
                f"text-embeddings-router --model-id /data/{RERANKING} \n"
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
    assert run["wiki_wide_settings"] == {
        "assistant": {**ASSISTANT, "sentences_given": 12},
        "indexing": {**INDEXING, "passage_overlap_tokens": 0},
    }
    assert run["limits"] == {
        "relevance": {"limit": 0.31, "provider": "reranking", "model": RERANKING},
        "checking": {"limit": 0.62, "provider": "checking", "model": CHECKING},
    }
    assert run["where_models_ran"] == [
        {"purpose": "answering", "model": "qwen3:8b", "ran_on": "GPU", "as_listed": "100% GPU"},
        {"purpose": "embedding", "model": "bge-m3", "ran_on": "processor", "as_listed": "100% CPU"},
        {"purpose": "reranking", "model": RERANKING, "ran_on": "GPU"},
        {"purpose": "checking", "model": CHECKING, "ran_on": "processor"},
    ]
    # As today: answer memory emptied before each of the two repetitions.
    assert containers.statements() == ["DELETE FROM answer_memory"] * 2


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


def test_what_the_two_commands_printed_is_kept_in_the_runs_folder_as_it_was(tmp_path, installation):
    containers = Containers(tmp_path)

    _, run = asked(tmp_path, containers)

    assert (run["folder"] / "ollama_ps.txt").read_text(encoding="utf-8") == containers.prints["--ollama-ps"]
    assert (run["folder"] / "gpu_processes.txt").read_text(encoding="utf-8") == containers.prints["--gpu-processes"]
