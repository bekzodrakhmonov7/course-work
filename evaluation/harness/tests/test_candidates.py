"""The candidates of the leakage suite: the same search for the same question and session hub, run in the API
container under the API service's database account (spec, "Candidates")."""

import sys
import types
import uuid

import pytest

from evaluation.harness.candidates import CandidatesFailed, read_output, requests_of, script

LOAD = {
    "accounts": {"one-hub-2": "user-1", "many-hubs": "user-2"},
    "hubs": {"H1": "hub-1", "H2": "hub-2"},
}


def test_each_accepted_answer_asks_its_own_question_in_its_own_chat_session_as_its_asker():
    lines = [
        {"id": "L01", "repetition": 1, "accepted": True, "asker": "one-hub-2", "hub": "H2", "question": "Weeks?", "session_id": "s1"},
        {"id": "L02", "repetition": 1, "accepted": False, "asker": "many-hubs", "hub": "H1", "question": "Q", "outcome": "refused"},
    ]

    assert requests_of(lines, LOAD) == [
        {"key": "L01#1", "question": "Weeks?", "hub_id": "hub-2", "asker_id": "user-1", "session_id": "s1"}
    ]


HUB, ASKER, SESSION = (str(uuid.UUID(int=n)) for n in (1, 2, 3))


def fake_wiki(monkeypatch, searched):
    """The wiki's modules as the script imports them, its search recording how it was called."""

    class Index:
        def __init__(self, **given):
            searched.append(("made", given["settings_for_tests"]))

        async def search(self, question, hub_ids, limit, *, asker, chat_session):
            searched.append((question, hub_ids, limit, asker, chat_session))
            if question == "fails":
                raise RuntimeError("provider down")
            return [
                types.SimpleNamespace(
                    id=uuid.UUID(int=9), page_id=uuid.UUID(int=8), hub_id=uuid.UUID(int=1), attachment_id=None,
                    page_version_id=uuid.UUID(int=7), attachment_version_id=None, source_type="page", position=0,
                    distance=0.2, meaning_place=1, word_place=None, text="read access after 6 weeks",
                )
            ]

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def execute(self, statement):
            return types.SimpleNamespace(scalar=lambda: "wiki_api")

    for_tests = types.SimpleNamespace(names_on=lambda: ["WIKI_TEST_WITHOUT_HUB_FILTER"])
    modules = {
        "sqlalchemy": types.SimpleNamespace(text=lambda sql: sql),
        "course_work.config": types.SimpleNamespace(get_settings=lambda: None),
        "course_work.database": types.SimpleNamespace(AsyncSessionLocal=Session),
        "course_work.services.ai.model_giver": types.SimpleNamespace(ModelGiver=lambda *a: None),
        "course_work.services.ai.providers": types.SimpleNamespace(installation_providers=lambda: None),
        "course_work.services.search_index": types.SimpleNamespace(DoclingExtractor=lambda: None, SearchIndex=Index),
        "course_work.services.search_index._index": types.SimpleNamespace(CANDIDATES=20),
        "course_work.services.storage": types.SimpleNamespace(get_storage_service=lambda: None),
        "course_work.settings_for_tests": types.SimpleNamespace(settings_for_tests=lambda settings: for_tests),
    }
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)


def test_the_script_runs_the_wikis_search_as_the_asker_in_the_chat_session_keeping_both_lists_whole(
    monkeypatch, capsys
):
    searched = []
    fake_wiki(monkeypatch, searched)
    requests = [
        {"key": "L01#1", "question": 'Weeks "of" ą?', "hub_id": HUB, "asker_id": ASKER, "session_id": SESSION},
        {"key": "L02#1", "question": "fails", "hub_id": HUB, "asker_id": ASKER, "session_id": SESSION},
    ]

    exec(compile(script(requests), "candidates", "exec"), {"__name__": "__main__"})

    assert searched[1] == ('Weeks "of" ą?', [uuid.UUID(HUB)], 40, uuid.UUID(ASKER), uuid.UUID(SESSION))
    read = read_output(capsys.readouterr().out)
    assert read["database_account"] == "wiki_api"
    assert read["settings_for_tests"] == ["WIKI_TEST_WITHOUT_HUB_FILTER"]
    assert read["searches"]["L01#1"]["passages"] == [
        {
            "passage_id": str(uuid.UUID(int=9)), "page_id": str(uuid.UUID(int=8)), "hub_id": HUB,
            "attachment_id": None, "page_version_id": str(uuid.UUID(int=7)), "attachment_version_id": None,
            "source_type": "page", "position": 0, "distance": 0.2, "meaning_place": 1, "word_place": None,
            "text": "read access after 6 weeks",
        }
    ]
    assert read["searches"]["L02#1"] == {"key": "L02#1", "error": "RuntimeError: provider down"}


def test_the_output_is_read_past_any_log_line_and_names_the_database_account():
    output = 'INFO something logged\nCANDIDATES {"database_account": "wiki_api", "settings_for_tests": [], "searches": [{"key": "L01#1", "passages": []}]}\n'

    read = read_output(output)

    assert read["database_account"] == "wiki_api"
    assert read["searches"] == {"L01#1": {"key": "L01#1", "passages": []}}


def test_output_without_the_result_is_a_failure():
    with pytest.raises(CandidatesFailed):
        read_output("Traceback (most recent call last): ...")
