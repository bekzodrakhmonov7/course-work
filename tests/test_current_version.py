"""A page version becomes current when its indexing is done, and answers come from it (docs/adr/0005).

Pages are saved and questions asked over HTTP; the worker is the wiki's second
process, which the test steps itself (`client.worker.step()`). Which passages a
question is answered from is read from the sources the answer lists.
"""

import asyncio
import uuid
from unittest.mock import AsyncMock, patch

from course_work.models import WorkState
from tests.api import WikiClient, add_first_system_administrator, auth_header, login, run_the_worker, wiki_client
from tests.hubs import create_hub
from tests.test_chat import sse_events, start_session
from tests.test_indexing_work import HeldEmbedding


class Hub:
    """A hub of the first system administrator, with a chat session of theirs to ask in."""

    def __init__(self, client: WikiClient, token: str, hub_id: str, chat_session_id: str):
        self.client, self.token, self.id, self.chat_session_id = client, token, hub_id, chat_session_id
        self.headers = auth_header(token)

    async def create(self, content: str, title: str = "Notes") -> str:
        created = await self.client.post(
            f"/hubs/{self.id}/pages", headers=self.headers, json={"title": title, "content": content}
        )
        assert created.status_code == 201, created.text
        return created.json()["id"]

    async def save(self, page_id: str, **changes) -> dict:
        saved = await self.client.patch(f"/hubs/{self.id}/pages/{page_id}", headers=self.headers, json=changes)
        assert saved.status_code == 200, saved.text
        return saved.json()

    async def answered_from(self, question: str = "anything") -> list[str]:
        """The texts of the passages a question in the hub is answered from, sorted."""

        async def astream(messages):
            yield type("Chunk", (), {"content": "Answer"})()

        llm = AsyncMock()
        llm.astream = astream
        with patch("course_work.services.rag.ai_retrieval.get_llm", return_value=llm):
            response = await self.client.post(
                f"/chat/sessions/{self.chat_session_id}/messages",
                headers={**self.headers, "Accept": "text/event-stream"},
                json={"content": question},
            )
        assert response.status_code == 200, response.text
        # No `sources` event when the question ends "not found".
        events = sse_events(response.text)
        return sorted(source["content"] for e in events if e["type"] == "sources" for source in e["sources"])

    async def found_by_words(self, question: str) -> list[str]:
        """The texts of the passages of the hub word search finds for `question`, sorted."""
        found = await self.client.search_index.word_search(question, [uuid.UUID(self.id)], limit=50)
        return sorted(passage.text for passage in found)


async def _hub(client: WikiClient) -> Hub:
    await add_first_system_administrator(client, "admin@example.com")
    token = await login(client, "admin@example.com")
    hub_id = (await create_hub(client, token, "Tea"))["id"]
    return Hub(client, token, hub_id, await start_session(client, token, hub_id))


async def _attempts(client: WikiClient) -> list[WorkState]:
    """Run the worker until nothing is due; what came of each piece of work it took."""
    attempts = []
    while (attempt := await client.worker.step()) is not None:
        attempts.append(attempt.state)
    return attempts


# ---------- answers come from the current version ----------


async def test_after_a_save_questions_are_answered_from_the_old_text_until_the_worker_has_finished(client):
    hub = await _hub(client)
    page_id = await hub.create("oolong")
    await run_the_worker(client)

    await hub.save(page_id, content="sencha")

    assert await hub.answered_from() == ["oolong"]
    await run_the_worker(client)
    assert await hub.answered_from() == ["sencha"]


async def test_while_a_version_is_indexed_questions_are_answered_from_the_previous_one_alone(sessions):
    embedding = HeldEmbedding()
    async with wiki_client(sessions, embedding=embedding) as client:
        hub = await _hub(client)
        page_id = await hub.create("oolong|assam")
        await run_the_worker(client)
        await hub.save(page_id, content="sencha|matcha")
        embedding.hold()

        indexing = asyncio.create_task(client.worker.step())
        await embedding.asked.wait()
        while_indexing = await hub.answered_from()
        embedding.answer.set()
        await indexing

        assert while_indexing == ["assam", "oolong"]
        assert await hub.answered_from() == ["matcha", "sencha"]


async def test_a_first_version_gives_no_answer_until_it_is_current(client):
    hub = await _hub(client)
    await hub.create("oolong")

    assert await hub.answered_from() == []
    await run_the_worker(client)
    assert await hub.answered_from() == ["oolong"]


async def test_a_version_saved_over_while_it_was_indexed_still_becomes_current_until_the_newer_one_is(sessions):
    embedding = HeldEmbedding()
    async with wiki_client(sessions, embedding=embedding) as client:
        hub = await _hub(client)
        page_id = await hub.create("oolong")
        await run_the_worker(client)
        await hub.save(page_id, content="sencha")
        embedding.hold()

        indexing = asyncio.create_task(client.worker.step())
        await embedding.asked.wait()
        await hub.save(page_id, content="matcha")
        embedding.answer.set()

        assert (await indexing).state == WorkState.done
        assert await hub.answered_from() == ["sencha"]
        assert await _attempts(client) == [WorkState.done]
        assert await hub.answered_from() == ["matcha"]


async def test_word_search_finds_the_words_of_the_current_version_only_and_switches_with_the_search_by_meaning(
    client,
):
    hub = await _hub(client)
    page_id = await hub.create("oolong")
    assert await hub.found_by_words("oolong") == []
    await run_the_worker(client)
    assert await hub.found_by_words("oolong") == ["oolong"]

    await hub.save(page_id, content="sencha")

    assert await hub.found_by_words("oolong sencha") == ["oolong"]
    await run_the_worker(client)
    assert await hub.found_by_words("oolong sencha") == ["sencha"]
    assert await hub.answered_from("oolong sencha") == ["sencha"]


# ---------- two saves before the worker runs ----------


async def test_two_saves_before_the_worker_runs_the_second_becomes_current_and_the_first_is_skipped(client):
    hub = await _hub(client)
    page_id = await hub.create("oolong")
    await run_the_worker(client)

    await hub.save(page_id, content="sencha")
    await hub.save(page_id, content="matcha")

    assert sorted(await _attempts(client)) == [WorkState.done, WorkState.skipped]
    assert await hub.answered_from() == ["matcha"]
    # The skipped version is not found by its words either.
    assert await hub.found_by_words("oolong sencha matcha") == ["matcha"]


async def test_work_for_a_version_older_than_the_current_one_is_skipped_and_the_current_one_stays(sessions):
    embedding = HeldEmbedding()
    async with wiki_client(sessions, embedding=embedding) as client:
        hub = await _hub(client)
        page_id = await hub.create("oolong")
        await run_the_worker(client)
        await hub.save(page_id, content="sencha")
        embedding.hold()
        # A worker takes the work of "sencha" and stops before it has finished.
        stopping = asyncio.create_task(client.worker.step())
        await embedding.asked.wait()
        stopping.cancel()
        embedding.answer.set()
        await hub.save(page_id, content="matcha")
        assert await _attempts(client) == [WorkState.done]

        # The work of "sencha" is taken again once the stopped worker's time is up.
        client.clock.pass_(minutes=10)

        assert await _attempts(client) == [WorkState.skipped]
        assert await hub.answered_from() == ["matcha"]


# ---------- the title ----------


async def test_renaming_a_page_writes_no_work_and_keeps_its_versions(client):
    hub = await _hub(client)
    page_id = await hub.create("oolong")
    await run_the_worker(client)

    renamed = await hub.save(page_id, title="Darjeeling")

    assert renamed["title"] == "Darjeeling"
    assert renamed["latest_version_number"] == 1
    assert await client.worker.step() is None
    assert await hub.answered_from() == ["oolong"]


async def test_the_title_of_a_page_is_in_no_passage_and_in_no_prompt(client):
    hub = await _hub(client)
    page_id = await hub.create("oolong", title="Zanzibar")
    await hub.save(page_id, title="Kilimanjaro", content="sencha")
    await run_the_worker(client)

    prompts: list[str] = []

    async def astream(messages):
        prompts.extend(message.content for message in messages)
        yield type("Chunk", (), {"content": "Answer"})()

    llm = AsyncMock()
    llm.astream = astream
    with patch("course_work.services.rag.ai_retrieval.get_llm", return_value=llm):
        asked = await client.post(
            f"/chat/sessions/{hub.chat_session_id}/messages",
            headers={**hub.headers, "Accept": "text/event-stream"},
            json={"content": "What is on the page?"},
        )

    assert asked.status_code == 200, asked.text
    assert await hub.answered_from() == ["sencha"]
    assert prompts and not any("Zanzibar" in prompt or "Kilimanjaro" in prompt for prompt in prompts)
    # Nor in the words of any passage.
    assert await hub.found_by_words("Zanzibar Kilimanjaro") == []
