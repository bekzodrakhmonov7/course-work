"""The script of part one of the grounded answer measurement; it never calls a real model here."""

import uuid

import pytest

from course_work.models import Hub, HubMembership, HubRole, NotFoundReason, QuestionEnd, QuestionRecord, User
from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import ModelGiver
from course_work.services.search_index import Found, Passage
from measurement import word_search
from measurement.grounded_answer import right_passages
from measurement.not_found import whole_way
from measurement.word_search import TEI_PROVIDERS, Question
from tests.fakes import FakeAnsweringModel, with_installation_fakes


def passage(text: str) -> Passage:
    return Passage(
        id=uuid.uuid4(), page_id=uuid.uuid4(), hub_id=uuid.uuid4(), attachment_id=None,
        page_version_id=None, attachment_version_id=None, source_type="page", position=0,
        text=text, distance=0.2, meaning_place=1, word_place=None,
    )  # fmt: skip


LEAVE, TRAVEL = passage("Leave is 25 days a year."), passage("Travel is booked by the office.")


class TwoPassagesIndex:
    """Finds the same two passages for every question; the fake reranking model scores their sentences above the
    relevance limit."""

    async def search(self, query, hub_ids, *, asker=None, chat_session=None):
        return Found([LEAVE, TRAVEL], nearest=0.2, by_words=False)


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


def question(text: str = "How long is leave?") -> Question:
    return Question("meaning", "en", text, "handbook", "25 days")


async def test_a_question_goes_the_whole_way_and_keeps_the_passages_it_was_given_and_which_held_the_answer(
    sessions, asker
):
    hub, user = asker
    model_giver = ModelGiver(
        (whole_way.provider(), *TEI_PROVIDERS),
        sessions,
        build=with_installation_fakes(lambda *_: FakeAnsweringModel(answer=["Leave is 25 ", "days [1]."])),
    )

    asked = await right_passages.ask(TwoPassagesIndex(), model_giver, sessions, hub, user, question(), LEAVE.id)

    assert (asked.question, asked.record.end, asked.record.answer, asked.record.named) == (
        question(), "answered", "Leave is 25 days [1].", [1]
    )
    assert asked.given == ["Leave is 25 days a year.", "Travel is booked by the office."]
    assert asked.holding == 1


def asked(text: str, answer: str, named: list[int], holding: int | None, end=QuestionEnd.answered, reason=None):
    record = QuestionRecord(question=text, answer=answer, named=named, end=end, reason=reason)
    return right_passages.Asked(question(text), record, [LEAVE.text, TRAVEL.text], holding)


def test_the_report_gives_the_three_shares_then_every_answer_sentence_by_sentence_beside_the_passages_it_names():
    results = [
        asked("How long is leave?", "Leave is 25 days [1]. Ask HR\nfor more.", [1], 1),
        asked("Who books travel?", "The office books it.[2][1] Taxis are EXP-TR-03 [9]!", [1, 2], 2),
        asked("How long is a day off?", "A day off is 8 hours [2].", [2], 1),
        asked("Who signs form F-17?", "The head of unit signs it.", [], None),
        asked("What is ISP-07?", "The hub does not answer.", [], 1, QuestionEnd.not_found, NotFoundReason.unanswered),
    ]

    assert right_passages.report(results, 0.4237).splitlines() == [
        "Relevance limit: 0.4237",
        "Name a passage            3/5  60%",
        "Name the right passage    2/5  40%",
        'Ended "not found"         1/5  20%',
        "",
        "How long is leave? (the answer is in [1])",
        "  answered",
        "  Leave is 25 days [1].",
        "      [1] Leave is 25 days a year.",
        "  Ask HR",
        "  for more.",
        "",
        "Who books travel? (the answer is in [2])",
        "  answered",
        "  The office books it.[2][1]",
        "      [1] Leave is 25 days a year.",
        "      [2] Travel is booked by the office.",
        "  Taxis are EXP-TR-03 [9]!",
        "",
        "How long is a day off? (the answer is in [1])",
        "  answered",
        "  A day off is 8 hours [2].",
        "      [2] Travel is booked by the office.",
        "",
        "Who signs form F-17? (the answer is in no passage given)",
        "  answered",
        "  The head of unit signs it.",
        "",
        "What is ISP-07? (the answer is in [1])",
        "  not found, unanswered",
        "  The hub does not answer.",
    ]


def test_the_script_measures_the_30_questions_with_the_models_the_not_found_measurement_names(monkeypatch, capsys):
    built, measured = [], []

    def build(provider, name, use):
        built.append((provider.name, name, use))
        return f"the {use.value} client"

    async def measure(model, answering, limit, questions):
        measured.append((answering, limit, len(questions)))
        raise word_search.Unusable("stopped by the test")

    monkeypatch.setattr(word_search, "build_client", build)
    monkeypatch.setattr(right_passages, "build_client", build)
    monkeypatch.setattr(right_passages, "_measure", measure)

    assert right_passages.main(["0.4237"]) == 1

    assert built == [("ollama", "bge-m3", Use.embedding), ("ollama", "qwen3:4b-instruct", Use.answering)]
    assert capsys.readouterr().out.splitlines()[:2] == [
        "Embedding model: bge-m3 of ollama at http://127.0.0.1:11434",
        "Answering model: qwen3:4b-instruct of ollama at http://127.0.0.1:11434",
    ]
    assert measured == [("the answering client", 0.4237, 30)]
