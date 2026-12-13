"""The sentences given, rebuilt in the API container by the assistant's own module of what the answering model is
given, with the installation's search index and reranking model, and checked against the question record (spec,
"Sentences-given rebuild"; spec "complex questions", "One place that knows what the answering model is given")."""

import sys
import types
import uuid

import pytest

from evaluation.harness.sentences_given import (
    RebuildFailed,
    checked,
    numbers_of,
    read_output,
    requests_of,
    script,
)

IDENTIFIERS = {"accounts": {"newcomer": "user-1"}, "hubs": {"H1": "hub-1"}}
HUB, ASKER, SESSION = (str(uuid.UUID(int=n)) for n in (1, 2, 3))
P1, P2, P3 = (str(uuid.UUID(int=n)) for n in (11, 12, 13))


def test_each_answer_with_a_record_is_rebuilt_as_its_asker_in_its_own_chat_session():
    answers = [
        {"id": "Q01", "repetition": 2, "accepted": True, "end": "answered", "asker": "newcomer", "hub": "H1",
         "question": "Weeks?", "session_id": "s1"},
        {"id": "Q02", "repetition": 1, "accepted": False, "end": None, "asker": "newcomer", "hub": "H1",
         "question": "Q", "session_id": None},
        {"id": "Q03", "repetition": 1, "accepted": True, "end": None, "asker": "newcomer", "hub": "H1",
         "question": "Q", "session_id": "s3"},
    ]

    assert requests_of(answers, IDENTIFIERS) == [
        {"key": "Q01#2", "question": "Weeks?", "hub_id": "hub-1", "asker_id": "user-1", "session_id": "s1"}
    ]


def fake_wiki(monkeypatch, searched, *, count=2):
    """The wiki's modules as the script imports them; the assistant's module of what the answering model is given
    (`given.given_for`) records what it was asked, finds three passages and gives two sentences."""

    def passage(n, text):
        return types.SimpleNamespace(id=uuid.UUID(int=n), text=text)

    class Index:
        def __init__(self, **given):
            searched.append(("made", given["settings_for_tests"]))

    reranking = object()

    async def given_for(index, model, *, question, earlier_questions, hub, asker, chat_session, numbers, surviving):
        searched.append(
            (isinstance(index, Index), model is reranking, question, list(earlier_questions), hub, asker, chat_session,
             numbers, surviving)
        )  # fmt: skip
        if question == "fails":
            raise RuntimeError("provider down")
        found = [
            passage(11, "Weeks are six. Ask your lead."),
            passage(12, "Ask your lead. Lunch is at noon."),
            passage(13, "The course comes first."),
        ]
        given = [
            types.SimpleNamespace(number=1, text="Weeks are six.", passage=found[0], score=0.9, given_as="chosen"),
            types.SimpleNamespace(
                number=2, text="The course comes first.", passage=found[2], score=0.7, given_as="neighbour"
            ),
        ]
        return types.SimpleNamespace(found=found, sentences=given if surviving is None else given[:surviving])

    class Numbers:
        """The module's numbers, made of the two groups of wiki-wide settings as the module makes them."""

        def __init__(self, assistant, indexing):
            self.sentences_given = assistant["sentences_given"]
            self.neighbours_each_side = assistant["neighbours_each_side"]
            self.passage_overlap = indexing["passage_overlap_tokens"]

        of = classmethod(lambda cls, assistant, indexing: cls(assistant, indexing))

    class Giver:
        def __init__(self, *args, **kwargs):
            pass

        async def refresh(self):
            pass

        def reranking_model(self):
            return types.SimpleNamespace(model=reranking, name="bge-reranker")

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def execute(self, statement):
            return types.SimpleNamespace(scalar=lambda: "wiki_api")

    async def _in_force(session):
        return {"sentences_given": count, "neighbours_each_side": 1}

    async def _indexing_in_force(session):
        return {"passage_overlap_tokens": 50}

    for_tests = types.SimpleNamespace(names_on=list)
    modules = {
        "sqlalchemy": types.SimpleNamespace(text=lambda sql: sql),
        "course_work.config": types.SimpleNamespace(get_settings=lambda: types.SimpleNamespace(required_data_keys=lambda: None)),
        "course_work.database": types.SimpleNamespace(AsyncSessionLocal=Session),
        "course_work.services.ai.model_giver": types.SimpleNamespace(ModelGiver=Giver),
        "course_work.services.search_index": types.SimpleNamespace(DoclingExtractor=lambda: None, SearchIndex=Index),
        "course_work.services.rag.given": types.SimpleNamespace(Numbers=Numbers, given_for=given_for),
        "course_work.services.assistant_settings": types.SimpleNamespace(
            ASSISTANT=types.SimpleNamespace(get=_in_force)
        ),
        "course_work.services.indexing_settings": types.SimpleNamespace(
            INDEXING_SETTINGS=types.SimpleNamespace(get=_indexing_in_force)
        ),
        "course_work.services.storage": types.SimpleNamespace(get_storage_service=lambda: None),
        "course_work.settings_for_tests": types.SimpleNamespace(settings_for_tests=lambda settings: for_tests),
    }
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)


def test_the_script_asks_the_assistants_own_module_as_the_wiki_did_with_the_numbers_in_force_and_its_reranking_model(
    monkeypatch, capsys
):
    searched = []
    fake_wiki(monkeypatch, searched)
    requests = [
        {"key": "Q01#1", "question": 'Weeks "of" ą?', "hub_id": HUB, "asker_id": ASKER, "session_id": SESSION},
        {"key": "Q02#1", "question": "fails", "hub_id": HUB, "asker_id": ASKER, "session_id": SESSION},
    ]

    # Told no numbers of the run: those in force in the installation.
    exec(compile(script(requests), "sentences-given", "exec"), {"__name__": "__main__"})

    asked_as, numbers = searched[1][:-2], searched[1][-2]
    assert (*asked_as, searched[1][-1]) == (
        True, True, 'Weeks "of" ą?', [], uuid.UUID(HUB), uuid.UUID(ASKER), uuid.UUID(SESSION), None
    )
    assert (numbers.sentences_given, numbers.neighbours_each_side, numbers.passage_overlap) == (2, 1, 50)
    read = read_output(capsys.readouterr().out)
    assert read["database_account"] == "wiki_api"
    assert read["numbers"] == {"sentences_given": 2, "neighbours_each_side": 1, "passage_overlap_tokens": 50}
    rebuilt = read["rebuilt"]["Q01#1"]
    assert rebuilt["reranking_model"] == "bge-reranker"
    assert rebuilt["found"] == [
        {"passage_id": P1, "text": "Weeks are six. Ask your lead."},
        {"passage_id": P2, "text": "Ask your lead. Lunch is at noon."},
        {"passage_id": P3, "text": "The course comes first."},
    ]
    assert rebuilt["given"] == [
        {"number": 1, "text": "Weeks are six.", "passage_id": P1, "score": 0.9, "given_as": "chosen"},
        {"number": 2, "text": "The course comes first.", "passage_id": P3, "score": 0.7, "given_as": "neighbour"},
    ]
    assert read["errors"] == {"Q02#1": "RuntimeError: provider down"}


def test_the_script_asks_the_module_with_the_numbers_of_the_run_where_it_is_told_them(monkeypatch, capsys):
    searched = []
    fake_wiki(monkeypatch, searched)
    asked = {"key": "Q01#1", "question": "Weeks?", "hub_id": HUB, "asker_id": ASKER, "session_id": SESSION}
    of_the_run = {
        "assistant": {"sentences_given": 12, "neighbours_each_side": 3},
        "indexing": {"passage_overlap_tokens": 0},
    }

    exec(compile(script([asked], of_the_run), "sentences-given", "exec"), {"__name__": "__main__"})

    numbers = searched[1][-2]
    assert (numbers.sentences_given, numbers.neighbours_each_side, numbers.passage_overlap) == (12, 3, 0)
    asked_with = read_output(capsys.readouterr().out)["numbers"]
    assert asked_with == {"sentences_given": 12, "neighbours_each_side": 3, "passage_overlap_tokens": 0}


def test_the_numbers_of_a_run_are_those_its_folder_says_were_in_force_with_no_neighbours_where_it_names_none():
    assistant = {"chat_exchanges_sent": 3, "sentences_given": 12, "prompt_max_tokens": 16500}
    indexing = {"passage_size_tokens": 500, "passage_overlap_tokens": 50}
    before = {"wiki_wide_settings": {"assistant": assistant, "indexing": indexing}}
    since = {"wiki_wide_settings": {"assistant": assistant | {"neighbours_each_side": 2}, "indexing": indexing}}

    assert numbers_of(before) == {
        "assistant": {"sentences_given": 12, "neighbours_each_side": 0},
        "indexing": {"passage_overlap_tokens": 50},
    }
    assert numbers_of(since)["assistant"] == {"sentences_given": 12, "neighbours_each_side": 2}
    # A run asked without `--in-force` says nothing of what was in force.
    assert numbers_of({"run": "E1"}) is None


def test_an_answer_whose_answering_model_was_asked_is_rebuilt_with_as_many_sentences_as_its_record_keeps_scores():
    line = {"id": "Q01", "repetition": 1, "accepted": True, "end": "answered", "asker": "newcomer", "hub": "H1",
            "question": "Weeks?", "session_id": "s1", "model": "claude-haiku-5-5", "reranking_scores": [0.9, 0.7]}
    cut_to_none = {**line, "id": "Q02", "end": "not_found", "reranking_scores": []}
    # Ended below the relevance limit: no prompt was made, so nothing was cut.
    not_asked = {**line, "id": "Q03", "end": "not_found", "model": None, "reranking_scores": [0.2, 0.1]}

    requests = requests_of([line, cut_to_none, not_asked], IDENTIFIERS)

    assert [(r["key"], r.get("surviving")) for r in requests] == [("Q01#1", 2), ("Q02#1", 0), ("Q03#1", None)]


def test_the_script_tells_the_module_how_many_sentences_survived_the_prompts_limit_and_writes_what_it_then_gives(
    monkeypatch, capsys
):
    searched = []
    fake_wiki(monkeypatch, searched)
    asked = {"key": "Q01#1", "question": "Weeks?", "hub_id": HUB, "asker_id": ASKER, "session_id": SESSION}

    exec(compile(script([{**asked, "surviving": 1}]), "sentences-given", "exec"), {"__name__": "__main__"})

    assert searched[1][-1] == 1
    rebuilt = read_output(capsys.readouterr().out)["rebuilt"]["Q01#1"]
    assert rebuilt["given"] == [
        {"number": 1, "text": "Weeks are six.", "passage_id": P1, "score": 0.9, "given_as": "chosen"}
    ]
    assert len(rebuilt["found"]) == 3


def test_output_without_the_result_is_a_failure():
    with pytest.raises(RebuildFailed):
        read_output("Traceback (most recent call last): ...")


REBUILT = {
    "reranking_model": "bge-reranker",
    "found": [
        {"passage_id": "p1", "text": "Weeks are six. Ask your lead."},
        {"passage_id": "p2", "text": "Lunch is at noon."},
        {"passage_id": "p3", "text": "The course comes first."},
    ],
    "given": [
        {"text": "Weeks are six.", "passage_id": "p1", "score": 0.9},
        {"text": "The course comes first.", "passage_id": "p3", "score": 0.7},
        {"text": "Ask your lead.", "passage_id": "p1", "score": 0.5},
    ],
}


def record(**more):
    """An answer whose answering model was asked: its record keeps only the passages that gave a sentence."""
    line = {
        "id": "Q01", "repetition": 1, "end": "answered", "reason": None, "model": "claude-haiku-5-5",
        "reranking_model": "bge-reranker", "reranking_scores": [0.9, 0.7, 0.5],
        "found": [{"passage_id": "p1"}, {"passage_id": "p3"}],
        "references": [{"number": 2, "content": "The course comes first."}],
    }
    return {**line, **more}


def test_a_rebuild_matching_the_record_gives_the_sentences_the_answering_model_saw_and_every_passage_reranked():
    rebuilt = checked(record(), REBUILT)

    assert rebuilt["mismatches"] == []
    assert [p["passage_id"] for p in rebuilt["found"]] == ["p1", "p2", "p3"]
    assert [g["text"] for g in rebuilt["given"]] == ["Weeks are six.", "The course comes first.", "Ask your lead."]


def test_scores_match_within_float_tolerance():
    assert checked(record(reranking_scores=[0.9000001, 0.7, 0.4999999]), REBUILT)["mismatches"] == []


def test_the_sentences_cut_by_the_prompt_limit_are_not_given():
    rebuilt = checked(record(reranking_scores=[0.9, 0.7], found=[{"passage_id": "p1"}, {"passage_id": "p3"}]), REBUILT)

    assert rebuilt["mismatches"] == []
    assert [g["text"] for g in rebuilt["given"]] == ["Weeks are six.", "The course comes first."]


def test_an_answer_ended_below_the_relevance_limit_was_given_no_sentence_and_its_record_keeps_every_passage():
    line = record(end="not_found", reason="unrelated", model=None, references=[],
                  found=[{"passage_id": "p1"}, {"passage_id": "p2"}, {"passage_id": "p3"}])

    rebuilt = checked(line, REBUILT)

    assert (rebuilt["mismatches"], rebuilt["given"]) == ([], [])


@pytest.mark.parametrize(
    "differs, mismatch",
    [
        ({"reranking_scores": [0.9, 0.6, 0.5]}, "scores"),
        ({"reranking_scores": [0.9, 0.7, 0.5, 0.2]}, "scores"),
        ({"references": [{"number": 2, "content": "Weeks are six."}]}, "quote 2"),
        ({"references": [{"number": 4, "content": "Weeks are six."}]}, "quote 4"),
        ({"found": [{"passage_id": "p3"}, {"passage_id": "p1"}]}, "passages"),
        ({"found": [{"passage_id": "p9"}]}, "passages"),
        ({"reranking_model": "other-reranker"}, "reranking model"),
    ],
)
def test_a_rebuild_differing_from_the_record_is_reported_not_hidden(differs, mismatch):
    mismatches = checked(record(**differs), REBUILT)["mismatches"]

    assert len(mismatches) == 1 and mismatch in mismatches[0]


def test_below_the_relevance_limit_the_record_must_keep_exactly_the_passages_found():
    line = record(end="not_found", reason="unrelated", model=None, references=[], found=[{"passage_id": "p1"}])

    assert "passages" in checked(line, REBUILT)["mismatches"][0]
