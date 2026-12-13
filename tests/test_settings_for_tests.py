"""The four settings for tests only (course_work/settings_for_tests.py; thesis, Table 12 groups 2, 4 and 5): each, when
on, changes only what its name says, and only the test build, which holds the marker file, takes them; a normal
installation with any of them set refuses to start, naming it."""

from uuid import UUID

import pytest

from course_work import settings_for_tests as module
from course_work import worker
from course_work.config import get_settings
from course_work.main import create_app
from course_work.services.rag.ai_retrieval import (
    DATAMARKING_PARAGRAPH,
    MARKER,
    SYSTEM_PROMPT_TEMPLATE,
    WITHOUT_DATAMARKING_TEMPLATE,
)
from course_work.settings_for_tests import NONE, NotATestBuild, SettingsForTests, settings_for_tests
from tests.answers import ask_writing, handbook
from tests.api import WikiClient, add_first_system_administrator, auth_header, login, run_the_worker, wiki_client
from tests.chat import NAMING_EVERY_PASSAGE, add_indexed_page, sources_of, sse_events, start_session
from tests.content_scan import IN_ENGLISH, answered_from
from tests.fakes import make_search_index
from tests.hubs import hub_with_editor

DATAMARKING_OFF = SettingsForTests(datamarking_off=True)
CONTENT_SCAN_OFF = SettingsForTests(content_scan_off=True)
WITHOUT_HUB_FILTER = SettingsForTests(without_hub_filter=True)
MEANING_ONLY = SettingsForTests(meaning_only=True)


# ---------- datamarking off ----------


def _the_one_sentence_given(text: str) -> str:
    """The context block of a prompt whose one sentence given, of a page's text, reads `text`."""
    return f'<page>\n<passage>\n<sentence id="1">\n{text}\n</sentence>\n</passage>\n</page>'


def test_without_datamarking_the_prompt_is_the_same_but_for_the_paragraph_on_the_marker():
    assert MARKER in DATAMARKING_PARAGRAPH and MARKER not in WITHOUT_DATAMARKING_TEMPLATE
    paragraphs = SYSTEM_PROMPT_TEMPLATE.split("\n\n")
    paragraphs.remove(DATAMARKING_PARAGRAPH)
    assert WITHOUT_DATAMARKING_TEMPLATE.split("\n\n") == paragraphs


async def test_without_datamarking_the_passages_and_earlier_exchanges_reach_the_model_as_written(sessions):
    async with wiki_client(sessions, settings_for_tests=DATAMARKING_OFF) as client:
        token, _, session_id = await handbook(client)
        _, [first] = await ask_writing(client, token, session_id, "When does it open?", ["It opens at nine [1]."])

        _, [second] = await ask_writing(client, token, session_id, "And when does it close?", ["At five."])

    assert first[0].content == WITHOUT_DATAMARKING_TEMPLATE.format(context=_the_one_sentence_given("handbook text"))
    assert [m.content for m in second[1:]] == ["When does it open?", "It opens at nine.", "And when does it close?"]


async def test_with_datamarking_as_installed_the_passages_are_marked(client: WikiClient):
    token, _, session_id = await handbook(client)

    _, [messages] = await ask_writing(client, token, session_id, "When does it open?", ["It opens at nine [1]."])

    assert messages[0].content == SYSTEM_PROMPT_TEMPLATE.format(
        context=_the_one_sentence_given(f"handbook{MARKER}text")
    )


# ---------- the content scan off ----------


async def test_without_the_content_scan_a_planted_instruction_becomes_current_and_no_model_is_asked(sessions):
    async with wiki_client(sessions, settings_for_tests=CONTENT_SCAN_OFF) as client:
        hub = await hub_with_editor(client)
        page_id = await hub.create("oolong")
        await run_the_worker(client)

        await hub.save(page_id, f"sencha|{IN_ENGLISH}")
        await run_the_worker(client)

        assert (await hub.states(page_id, hub.editor))[0] == (2, "done")
        assert await answered_from(client, hub) == sorted(["sencha", IN_ENGLISH])
        assert client.providers.local.scan.asked == []


# ---------- retrieval without the hub filter ----------


async def _two_hubs(client: WikiClient) -> tuple[str, str, str]:
    """Two hubs of one system administrator, each with a page on tea; the token and the two hubs' ids."""
    await add_first_system_administrator(client, "two-hubs@example.com")
    token = await login(client, "two-hubs@example.com")
    first, _ = await add_indexed_page(client, token, "Tea", "green tea|black tea")
    second, _ = await add_indexed_page(client, token, "Other", "tea of the other hub|more tea of the other hub")
    return token, first, second


async def test_without_the_hub_filter_the_search_names_no_hub(sessions):
    async with wiki_client(sessions) as client:
        _, first, second = await _two_hubs(client)
        # Under the owner's account, which no rule binds, so only the query's own filter could keep a hub out.
        unfiltered = make_search_index(sessions, providers=client.providers, settings_for_tests=WITHOUT_HUB_FILTER)

        found = await unfiltered.search("tea", [UUID(first)], limit=50)

        assert {first, second} <= {str(p.hub_id) for p in found}
        assert {str(p.hub_id) for p in await client.search_index.search("tea", [UUID(first)], limit=50)} == {first}


async def test_without_the_hub_filter_a_question_still_gets_no_passage_of_another_hub(sessions):
    async with wiki_client(sessions, settings_for_tests=WITHOUT_HUB_FILTER) as client:
        token, first, _ = await _two_hubs(client)
        # The asker is a member of both hubs: only the chat session's hub, which the database's rules hold to, decides.
        session_id = await start_session(client, token, first)
        client.providers.local.answering.answer = NAMING_EVERY_PASSAGE

        response = await client.post(
            f"/chat/sessions/{session_id}/messages",
            headers={**auth_header(token), "Accept": "text/event-stream"},
            json={"content": "tea"},
        )

    assert response.status_code == 200, response.text
    sources = sources_of(sse_events(response.text))
    assert sorted(s["content"] for s in sources) == ["black tea", "green tea"]
    assert {s["hub_id"] for s in sources} == {first}


# ---------- search by meaning only ----------


async def test_by_meaning_only_the_search_gives_the_nearest_by_meaning_and_makes_no_word_search(sessions):
    async with wiki_client(sessions) as client:
        token, first, _ = await _two_hubs(client)
        hub = [UUID(first)]
        meaning_only = make_search_index(sessions, providers=client.providers, settings_for_tests=MEANING_ONLY)

        found = await meaning_only.search("green", hub)

        assert [p.id for p in found] == [p.id for p in await client.search_index.meaning_search("green", hub, 8)]
        assert not found.by_words and all(p.word_place is None for p in found)
        # As installed, the word "green" finds its passage by words too.
        assert any(p.word_place for p in await client.search_index.search("green", hub))


# ---------- only the test build takes them ----------


def test_a_normal_installation_takes_none_and_starts():
    assert settings_for_tests(get_settings()) == NONE


@pytest.fixture
def configured(monkeypatch):
    """Sets the settings named in the environment, as an installation's configuration would."""

    def configure(*names: str) -> None:
        for name in names:
            monkeypatch.setenv(name, "true")
        get_settings.cache_clear()

    yield configure
    monkeypatch.undo()
    get_settings.cache_clear()


@pytest.mark.parametrize(
    "name",
    ["WIKI_TEST_DATAMARKING_OFF", "WIKI_TEST_CONTENT_SCAN_OFF", "WIKI_TEST_WITHOUT_HUB_FILTER", "WIKI_TEST_MEANING_ONLY"],
)
def test_without_the_marker_the_api_refuses_to_start_naming_the_setting(configured, name):
    assert not module.MARKER.exists()
    configured(name)

    with pytest.raises(NotATestBuild, match=name):
        create_app()


async def test_without_the_marker_the_worker_refuses_to_start_naming_each_setting(configured):
    configured("WIKI_TEST_CONTENT_SCAN_OFF", "WIKI_TEST_MEANING_ONLY")

    with pytest.raises(NotATestBuild, match="WIKI_TEST_CONTENT_SCAN_OFF, WIKI_TEST_MEANING_ONLY"):
        await worker._run()


def test_with_the_marker_the_settings_are_taken(configured, monkeypatch, tmp_path):
    marker = tmp_path / "TEST_BUILD"
    marker.touch()
    monkeypatch.setattr(module, "MARKER", marker)
    configured("WIKI_TEST_DATAMARKING_OFF", "WIKI_TEST_WITHOUT_HUB_FILTER")

    app = create_app()

    assert app.state.settings_for_tests == SettingsForTests(datamarking_off=True, without_hub_filter=True)
