"""The script that runs the "not found" measurement the whole way; it never calls a real model here."""

import uuid

import pytest

from course_work.models import Hub, HubMembership, HubRole, NotFoundReason, QuestionEnd, QuestionRecord, User
from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import ModelGiver
from course_work.services.search_index import Found, Passage
from measurement import not_found, word_search
from measurement.not_found import whole_way
from measurement.word_search import TEI_PROVIDERS
from tests.fakes import FakeAnsweringModel, with_installation_fakes


class OnePassageIndex:
    """Finds one passage for every question, at the distance the test gives, and nothing by words, with the closeness
    limit of the hub's embedding model, as the search index does."""

    def __init__(self, nearest: float, model_giver: ModelGiver):
        self.nearest = nearest
        self.model_giver = model_giver

    async def search(self, query, hub_ids, *, asker=None, chat_session=None):
        embedding = await self.model_giver.model(hub_ids[0], Use.embedding)
        passage = Passage(
            id=uuid.uuid4(), page_id=uuid.uuid4(), hub_id=hub_ids[0], attachment_id=None,
            page_version_id=None, attachment_version_id=None, source_type="page", position=0,
            text="Leave is 25 days a year.", distance=self.nearest, meaning_place=1, word_place=None,
        )  # fmt: skip
        return Found([passage], nearest=self.nearest, by_words=False, closeness_limit=embedding.closeness_limit)


@pytest.fixture
async def asker(sessions):
    """A member of the hub "Handbook"; returns (the hub, the member)."""
    async with sessions() as session:
        hub, user = Hub(name="Handbook"), User(email="asker@example.com", password_hash="x")
        session.add_all([hub, user])
        await session.flush()
        session.add(HubMembership(hub_id=hub.id, user_id=user.id, role=HubRole.viewer))
        await session.commit()
    return hub, user


@pytest.fixture
def run(sessions, asker):
    """Asks a question as the script does: the nearest passage at the distance given, the embedding model with the
    closeness limit given, and the answering model writing the chunks given, as a real one following the prompt
    would."""
    hub, user = asker

    async def ask(question: str, *, nearest: float, writes: list[str], limit: float | None = 0.5) -> QuestionRecord:
        model_giver = ModelGiver(
            (whole_way.provider(limit), *TEI_PROVIDERS),
            sessions,
            build=with_installation_fakes(lambda *_: FakeAnsweringModel(answer=writes)),
        )
        return await whole_way.ask(OnePassageIndex(nearest, model_giver), model_giver, sessions, hub, user, question)

    return ask


async def test_a_question_goes_the_whole_way_and_its_question_record_tells_how_it_ended(run):
    writes = ["The documentation does not tell."]

    far = await run("How many moons has Jupiter?", nearest=0.7, writes=writes)
    near = await run("Who signs form F-17?", nearest=0.3, writes=writes)

    # Beyond the limit no model is asked; within it an answer showing no quote ends it.
    assert (far.question, far.end, far.reason, far.model) == (
        "How many moons has Jupiter?", "not_found", "unrelated", None
    )
    assert (near.question, near.end, near.reason, near.model) == (
        "Who signs form F-17?", "not_found", "unanswered", "qwen3:4b-instruct"
    )


async def test_every_question_is_the_first_of_its_session_so_the_limit_applies_to_each(run):
    writes = ["Leave is ", "25 days [1]."]

    first = await run("How many moons has Jupiter?", nearest=0.7, writes=writes)
    second = await run("How many moons has Saturn?", nearest=0.7, writes=writes)
    # A run without a limit measures the model alone.
    alone = await run("How long is leave?", nearest=0.7, writes=writes, limit=None)

    assert [(r.end, r.reason) for r in (first, second)] == [("not_found", "unrelated")] * 2
    assert (alone.end, alone.answer) == ("answered", "Leave is 25 days [1].")


def ended(kind: str, question: str, end: QuestionEnd, reason: NotFoundReason | None = None, model="a-model"):
    """A question of `kind` and the question record of how it ended; `model` None when no model was asked."""
    record = QuestionRecord(question=question, end=end, reason=reason, model=model)
    return not_found.Question(kind, "en", question), record


def test_the_report_gives_the_right_ends_of_each_kind_the_reasons_the_model_gave_and_every_wrong_end():
    answered, unrelated, unanswered = QuestionEnd.answered, NotFoundReason.unrelated, NotFoundReason.unanswered
    results = [
        ended("answered", "Who signs form F-17?", answered),
        ended("answered", "What does ISP-07 require?", QuestionEnd.not_found, unanswered),
        ended("answered", "Kas tvirtina sutartį?", QuestionEnd.failed),
        ended("unrelated", "How many moons has Jupiter?", QuestionEnd.not_found, unrelated, model=None),
        ended("unrelated", "Who won the 2018 World Cup?", QuestionEnd.not_found, unanswered),
        ended("unrelated", "What is the capital of Peru?", answered),
        ended("unanswered", "Who sits on the procurement board?", QuestionEnd.not_found, unanswered),
        ended("unanswered", "Which VPN client do I install?", QuestionEnd.not_found, unrelated),
    ]

    assert whole_way.report(results, 0.4237).splitlines() == [
        "Closeness limit: 0.4237",
        "kind        right end   not found by the limit  by the model",
        "answered      1/3  33%                       0             1",
        "unrelated     2/3  67%                       1             1",
        "unanswered    2/2 100%                       0             2",
        "",
        "The reason the model gave, by the kind the question was written as:",
        "kind        unrelated  unanswered",
        "answered            0           1",
        "unrelated           0           1",
        "unanswered          1           1",
        "",
        "Ended wrongly:",
        "  [answered] What does ISP-07 require?: not found, unanswered, by the model",
        "  [answered] Kas tvirtina sutartį?: failed",
        "  [unrelated] What is the capital of Peru?: answered",
    ]


def test_an_unsupported_answer_is_an_answered_end_of_a_question_with_an_answer():
    results = [
        ended("answered", "Who signs form F-17?", QuestionEnd.unsupported),
        ended("unrelated", "What is the capital of Peru?", QuestionEnd.unsupported),
    ]

    lines = whole_way.report(results, 0.4237).splitlines()

    assert lines[2:4] == [
        "answered      1/1 100%                       0             0",
        "unrelated     0/1   0%                       0             0",
    ]
    assert lines[-1] == "  [unrelated] What is the capital of Peru?: unsupported"


def test_a_run_without_a_limit_says_the_model_alone_decided():
    results = [ended("answered", "Who signs form F-17?", QuestionEnd.answered)]

    assert whole_way.report(results, None).splitlines()[0] == "Closeness limit: none, the answering model alone decides"


def test_the_script_measures_with_the_models_it_names_and_the_limit_it_is_given(monkeypatch, capsys):
    built, measured = [], []

    def build(provider, name, use):
        built.append((provider.name, name, use))
        return f"the {use.value} client"

    async def measure(model, answering, limit, questions, name=None):
        measured.append((answering, limit))
        raise word_search.Unusable("stopped by the test")

    monkeypatch.setattr(word_search, "build_client", build)
    monkeypatch.setattr(whole_way, "build_client", build)
    monkeypatch.setattr(whole_way, "_measure", measure)

    assert whole_way.main(["0.4237"]) == 1

    assert built == [("ollama", "bge-m3", Use.embedding), ("ollama", "qwen3:4b-instruct", Use.answering)]
    assert capsys.readouterr().out.splitlines()[:2] == [
        "Embedding model: bge-m3 of ollama at http://127.0.0.1:11434",
        "Answering model: qwen3:4b-instruct of ollama at http://127.0.0.1:11434",
    ]
    assert measured == [("the answering client", 0.4237)]
    # The limit is the embedding model's, as providers.toml gives it.
    embedding, answering = whole_way.provider(0.4237).models
    assert (embedding.name, embedding.closeness_limit, answering.closeness_limit) == ("bge-m3", 0.4237, None)


def test_a_named_anthropic_model_answers_with_the_key_of_its_file(monkeypatch, capsys, tmp_path):
    key_file = tmp_path / "anthropic.key"
    key_file.write_text("not a real key")
    built, measured = [], []

    def build(provider, name, use):
        built.append((provider.name, provider.kind, provider.location, provider.key_file, name, use))
        return f"the {use.value} client"

    async def measure(model, answering, limit, questions, name=None):
        measured.append((answering, limit))
        raise word_search.Unusable("stopped by the test")

    monkeypatch.setattr(word_search, "build_client", build)
    monkeypatch.setattr(whole_way, "build_client", build)
    monkeypatch.setattr(whole_way, "_measure", measure)

    assert whole_way.main(["0.4237", "--anthropic", "claude-sonnet-5-5", "--key-file", str(key_file)]) == 1

    assert built[1] == ("anthropic", "anthropic", "cloud", key_file, "claude-sonnet-5-5", Use.answering)
    assert capsys.readouterr().out.splitlines()[1] == "Answering model: claude-sonnet-5-5 of anthropic (cloud)"
    assert measured == [("the answering client", 0.4237)]


def test_an_anthropic_model_needs_its_key_file(tmp_path):
    with pytest.raises(SystemExit):
        whole_way.main(["--anthropic", "claude-sonnet-5-5"])
    with pytest.raises(SystemExit):
        whole_way.main(["--anthropic", "claude-sonnet-5-5", "--key-file", str(tmp_path / "missing.key")])


def test_an_anthropic_model_declared_to_refuse_a_temperature_is_sent_none():
    assert "temperature" not in whole_way.build_client.__wrapped__(
        whole_way.cloud_provider("claude-sonnet-5-5", None, takes_no_temperature=True),
        "claude-sonnet-5-5",
        Use.answering,
    ).model_dump(exclude_none=True)


def test_a_named_ollama_model_answers_in_place_of_the_measurements_own(monkeypatch, capsys):
    built, measured = [], []

    def build(provider, name, use):
        built.append((provider.name, name, use))
        return f"the {use.value} client"

    async def measure(model, answering, limit, questions, name=None):
        measured.append((answering, limit, name))
        raise word_search.Unusable("stopped by the test")

    monkeypatch.setattr(word_search, "build_client", build)
    monkeypatch.setattr(whole_way, "build_client", build)
    monkeypatch.setattr(whole_way, "_measure", measure)

    assert whole_way.main(["0.3914", "--ollama", "qwen3:8b"]) == 1

    assert built[1] == ("ollama", "qwen3:8b", Use.answering)
    assert capsys.readouterr().out.splitlines()[1] == "Answering model: qwen3:8b of ollama at http://127.0.0.1:11434"
    assert measured == [("the answering client", 0.3914, "qwen3:8b")]
    assert [m.name for m in whole_way.provider(0.3914, "qwen3:8b").models] == ["bge-m3", "qwen3:8b"]


def test_ollama_and_anthropic_exclude_each_other(tmp_path):
    key_file = tmp_path / "anthropic.key"
    key_file.write_text("not a real key")
    with pytest.raises(SystemExit):
        whole_way.main(["--ollama", "qwen3:8b", "--anthropic", "claude-sonnet-5-5", "--key-file", str(key_file)])
