"""The script that runs the "not found" measurement the whole way; it never calls a real model here."""

import uuid
from types import SimpleNamespace

import pytest

from course_work.config import get_settings
from course_work.models import Hub, HubMembership, HubRole, NotFoundReason, QuestionEnd, QuestionRecord, User
from course_work.services.search_index import Found, Passage
from measurement import not_found
from measurement.not_found import whole_way


class OnePassageIndex:
    """Finds one passage for every question, at the distance the test gives, and nothing by words."""

    def __init__(self, nearest: float):
        self.nearest = nearest

    async def search(self, query, hub_ids):
        passage = Passage(
            id=uuid.uuid4(), page_id=uuid.uuid4(), hub_id=hub_ids[0], attachment_id=None,
            page_version_id=None, attachment_version_id=None, source_type="page", position=0,
            text="Leave is 25 days a year.", distance=self.nearest, meaning_place=1, word_place=None,
        )  # fmt: skip
        return Found([passage], nearest=self.nearest, by_words=False)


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
def model_writes(monkeypatch):
    """Makes the answering model write the chunks given, as a real one following the prompt would."""

    def writes(*chunks: str):
        async def astream(messages):
            for chunk in chunks:
                yield SimpleNamespace(content=chunk)

        monkeypatch.setattr("course_work.services.rag.ai_retrieval.get_llm", lambda: SimpleNamespace(astream=astream))

    return writes


@pytest.fixture(autouse=True)
def settings(monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_llm_model", "fake-answering-model")
    monkeypatch.setattr(get_settings(), "ai_embedding_closeness_limit", 0.5)
    return get_settings()


async def test_a_question_goes_the_whole_way_and_its_question_record_tells_how_it_ended(
    sessions, asker, model_writes
):
    hub, user = asker
    model_writes("[[NOT FOUND: unanswered]]")

    far = await whole_way.ask(OnePassageIndex(0.7), sessions, hub, user, "How many moons has Jupiter?")
    near = await whole_way.ask(OnePassageIndex(0.3), sessions, hub, user, "Who signs form F-17?")

    # Beyond the limit no model is asked; within it the model's mark ends the question.
    assert (far.question, far.end, far.reason, far.model) == (
        "How many moons has Jupiter?", "not_found", "unrelated", None
    )
    assert (near.question, near.end, near.reason, near.model) == (
        "Who signs form F-17?", "not_found", "unanswered", "fake-answering-model"
    )


async def test_every_question_is_the_first_of_its_session_so_the_limit_applies_to_each(
    sessions, asker, settings, model_writes
):
    hub, user = asker
    model_writes("Leave is ", "25 days.")

    first = await whole_way.ask(OnePassageIndex(0.7), sessions, hub, user, "How many moons has Jupiter?")
    second = await whole_way.ask(OnePassageIndex(0.7), sessions, hub, user, "How many moons has Saturn?")
    settings.ai_embedding_closeness_limit = None  # a run without a limit measures the model alone
    alone = await whole_way.ask(OnePassageIndex(0.7), sessions, hub, user, "How long is leave?")

    assert [(r.end, r.reason) for r in (first, second)] == [("not_found", "unrelated")] * 2
    assert (alone.end, alone.answer) == ("answered", "Leave is 25 days.")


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


def test_a_run_without_a_limit_says_the_model_alone_decided():
    results = [ended("answered", "Who signs form F-17?", QuestionEnd.answered)]

    assert whole_way.report(results, None).splitlines()[0] == "Closeness limit: none, the answering model alone decides"


@pytest.fixture
def environment(monkeypatch):
    """Lets a test set WIKI_* variables for the script; the settings are read afresh before and after."""
    get_settings.cache_clear()
    yield monkeypatch
    monkeypatch.undo()
    get_settings.cache_clear()


def test_without_an_answering_model_the_script_stops_before_touching_any_database(environment, capsys):
    environment.setenv("WIKI_AI_EMBEDDING_PROVIDER", "ollama")
    environment.setenv("WIKI_AI_EMBEDDING_MODEL", "nomic-embed-text")
    environment.setenv("WIKI_AI_LLM_PROVIDER", "")
    environment.setenv("WIKI_DATABASE_URL", "postgresql+asyncpg://nobody:nothing@127.0.0.1:1/none")

    assert whole_way.main(["0.4237"]) == 1

    assert capsys.readouterr().err.strip() == (
        "No answering model is configured, so nothing was measured: "
        "set WIKI_AI_LLM_PROVIDER and WIKI_AI_LLM_MODEL (see .env.example)."
    )
