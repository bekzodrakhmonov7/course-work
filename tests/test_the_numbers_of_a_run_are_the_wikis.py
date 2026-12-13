"""The evaluation's rebuild of the sentences given asks the assistant's one module with the numbers of a run (spec:
complex questions, "One place that knows what the answering model is given"): what it reads from a run's folder is
named as the wiki names its wiki-wide settings, and its script, run over the wiki's own module, writes what the module
gives. The harness's own tests stand in for the wiki with invented modules; here the two are held together. No
database and no model: the search index, the reranking model and the database session are invented."""

import sys
import uuid
from types import SimpleNamespace

from course_work.services.assistant_settings import ASSISTANT
from course_work.services.indexing_settings import INDEXING_SETTINGS
from course_work.services.rag.given import Numbers
from course_work.services.search_index import Found, Passage
from evaluation.harness.sentences_given import numbers_of, read_output, script
from tests.fakes import FakeRerankingModel

HUB, ASKER, CHAT_SESSION = (uuid.UUID(int=n) for n in (1, 2, 3))


def test_the_module_makes_its_numbers_of_what_a_runs_folder_says_was_in_force():
    # A run's folder keeps each group of wiki-wide settings whole, as the wiki lists it.
    assistant = {**ASSISTANT.defaults, "sentences_given": 12, "neighbours_each_side": 2}
    indexing = {**INDEXING_SETTINGS.defaults, "passage_overlap_tokens": 0}

    of_the_run = numbers_of({"wiki_wide_settings": {"assistant": assistant, "indexing": indexing}})

    assert Numbers.of(of_the_run["assistant"], of_the_run["indexing"]) == Numbers(
        sentences_given=12, neighbours_each_side=2, passage_overlap=0
    )


def test_a_runs_folder_of_before_the_neighbours_were_a_setting_is_asked_with_none_whatever_the_default_is_now():
    assistant = {name: value for name, value in ASSISTANT.defaults.items() if name != "neighbours_each_side"}

    of_the_run = numbers_of({"wiki_wide_settings": {"assistant": assistant, "indexing": INDEXING_SETTINGS.defaults}})

    assert Numbers.of(of_the_run["assistant"], of_the_run["indexing"]).neighbours_each_side == 0


def passage(position: int, text: str) -> Passage:
    return Passage(
        id=uuid.UUID(int=10 + position), page_id=uuid.UUID(int=4), hub_id=HUB, attachment_id=None,
        page_version_id=uuid.UUID(int=5), attachment_version_id=None, source_type="page", position=position,
        text=text, distance=0.3, meaning_place=position + 1, word_place=None,
    )  # fmt: skip


STEPS = passage(0, "Open the form. Fill it in. Sign it. Send it to HR. Wait for the mail.")
LUNCH = passage(1, "Ask your lead. Lunch is at noon. The office opens at nine.")


def the_installation(monkeypatch):
    """The API container's Python with the wiki's module of what the answering model is given, its numbers and its
    settings real, and a search index finding the two passages, a reranking model and a database session invented."""

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def execute(self, statement):
            return SimpleNamespace(scalar=lambda: "wiki_api")

    class Index:
        async def search(self, query, hub_ids, *, asker=None, chat_session=None):
            return Found([STEPS, LUNCH], nearest=0.3, by_words=False)

    reranking = FakeRerankingModel({"Sign it.": 0.9, "Lunch is at noon.": 0.8}, otherwise=0.1)

    class Giver:
        def __init__(self, *args, **kwargs):
            pass

        async def refresh(self):
            pass

        def reranking_model(self):
            return SimpleNamespace(model=reranking, name="bge-reranker")

    invented = {
        "course_work.config": SimpleNamespace(get_settings=lambda: SimpleNamespace(required_data_keys=lambda: None)),
        "course_work.database": SimpleNamespace(AsyncSessionLocal=Session),
        "course_work.services.ai.model_giver": SimpleNamespace(ModelGiver=Giver),
        "course_work.services.search_index": SimpleNamespace(
            DoclingExtractor=lambda: None, SearchIndex=lambda **given: Index()
        ),
        "course_work.services.storage": SimpleNamespace(get_storage_service=lambda: None),
        "course_work.settings_for_tests": SimpleNamespace(settings_for_tests=lambda settings: None),
    }
    for name, module in invented.items():
        monkeypatch.setitem(sys.modules, name, module)


def test_the_script_run_over_the_wikis_module_writes_the_numbers_and_each_sentence_given_as_the_module_gives_it(
    monkeypatch, capsys
):
    the_installation(monkeypatch)
    asked = {"question": "How do I sign?", "hub_id": str(HUB), "asker_id": str(ASKER), "session_id": str(CHAT_SESSION)}
    requests = [{"key": "Q01#1", **asked}, {"key": "Q01#2", **asked, "surviving": 3}]
    assistant = {**ASSISTANT.defaults, "sentences_given": 2, "neighbours_each_side": 1}
    indexing = {**INDEXING_SETTINGS.defaults, "passage_overlap_tokens": 0}
    run = {"wiki_wide_settings": {"assistant": assistant, "indexing": indexing}}

    exec(compile(script(requests, numbers_of(run)), "sentences-given", "exec"), {"__name__": "__main__"})

    read = read_output(capsys.readouterr().out)
    assert read["numbers"] == {"sentences_given": 2, "neighbours_each_side": 1, "passage_overlap": 0}
    assert read["errors"] == {}
    given = {key: [(g["number"], g["text"], g["given_as"], g["score"]) for g in read["rebuilt"][key]["given"]]
             for key in ("Q01#1", "Q01#2")}  # fmt: skip
    assert given["Q01#1"] == [
        (1, "Fill it in.", "neighbour", 0.1),
        (2, "Sign it.", "chosen", 0.9),
        (3, "Send it to HR.", "neighbour", 0.1),
        (4, "Ask your lead.", "neighbour", 0.1),
        (5, "Lunch is at noon.", "chosen", 0.8),
        (6, "The office opens at nine.", "neighbour", 0.1),
    ]
    # Three survived the cut of the prompt's limit: the worse chosen sentence left with its neighbours.
    assert given["Q01#2"] == [
        (1, "Fill it in.", "neighbour", 0.1),
        (2, "Sign it.", "chosen", 0.9),
        (3, "Send it to HR.", "neighbour", 0.1),
    ]
    assert {g["passage_id"] for g in read["rebuilt"]["Q01#2"]["given"]} == {str(STEPS.id)}
    assert [p["passage_id"] for p in read["rebuilt"]["Q01#1"]["found"]] == [str(STEPS.id), str(LUNCH.id)]
