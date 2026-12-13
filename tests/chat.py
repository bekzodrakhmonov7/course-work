import json
import uuid

from httpx import AsyncClient, Response

from tests.api import WikiClient, auth_header, from_elsewhere, run_the_worker
from tests.hubs import create_hub
from tests.pages import create_page


async def start_session(client: AsyncClient, token: str, hub_id: str, title: str | None = None) -> str:
    response = await client.post(
        "/chat/sessions", headers=auth_header(token), json={"hub_id": hub_id, "title": title}
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def add_indexed_page(client: AsyncClient, token: str, title: str, text: str) -> tuple[str, str]:
    """Create a hub with one page; the page is in the search index when this returns."""
    hub_id = (await create_hub(client, token, f"{title} hub"))["id"]
    page_id = await create_page(client, token, hub_id, title, content=text)
    await run_the_worker(client)
    return hub_id, page_id


def sse_events(body: str) -> list[dict]:
    return [json.loads(line[len("data: "):]) for line in body.splitlines() if line.startswith("data: ")]


# What a fake answering model writes to name every sentence it is given: the quotes show what was found. A test
# passage is one sentence, and the fake reranking model scores every sentence alike, so the sentences given are the
# passages found, best first.
NAMING_EVERY_PASSAGE = ["Answer [1][2][3][4][5][6][7][8]."]


def sources_of(events: list[dict]) -> list[dict]:
    """The quotes an answer showed, in order, from its `sentence` events."""
    return [quote for e in events if e["type"] == "sentence" for quote in e["quotes"]]


async def ask(client: AsyncClient, token: str, session_id: str, question: str):
    """Ask in a session, whose answering model answers "Answer"; return the response."""
    return await client.post(
        f"/chat/sessions/{session_id}/messages",
        headers={**auth_header(token), "Accept": "text/event-stream"},
        json={"content": question},
    )


async def limit_refused_events(client: WikiClient, token: str) -> list[dict]:
    """The security events of questions refused by a limit (`limit_refused`), read by the system administrator of
    `token` from an address of its own."""
    async with from_elsewhere(client) as reader:
        read = await reader.get("/admin/security-events", params={"type": "limit_refused"}, headers=auth_header(token))
    assert read.status_code == 200, read.text
    return read.json()["events"]


async def rename_session(client: AsyncClient, token: str, session_id: str, title: object) -> Response:
    return await client.patch(f"/chat/sessions/{session_id}", headers=auth_header(token), json={"title": title})


class HubWithChatSession:
    """A hub of the first system administrator, with a chat session of theirs to ask in."""

    def __init__(self, client: WikiClient, token: str, hub_id: str, chat_session_id: str):
        self.client, self.token, self.id, self.chat_session_id = client, token, hub_id, chat_session_id
        self.headers = auth_header(token)

    async def create(self, content: str, title: str = "Notes") -> str:
        return await create_page(self.client, self.token, self.id, title, content=content)

    async def save(self, page_id: str, **changes) -> dict:
        saved = await self.client.patch(f"/hubs/{self.id}/pages/{page_id}", headers=self.headers, json=changes)
        assert saved.status_code == 200, saved.text
        return saved.json()

    async def answered_from(self, question: str = "anything") -> list[str]:
        """The texts of the passages a question in the hub is answered from, sorted."""
        self.client.providers.local.answering.answer = NAMING_EVERY_PASSAGE
        response = await self.client.post(
            f"/chat/sessions/{self.chat_session_id}/messages",
            headers={**self.headers, "Accept": "text/event-stream"},
            json={"content": question},
        )
        assert response.status_code == 200, response.text
        # No quote when the question ends "not found".
        return sorted(quote["content"] for quote in sources_of(sse_events(response.text)))

    async def found_by_words(self, question: str) -> list[str]:
        """The texts of the passages of the hub word search finds for `question`, sorted."""
        found = await self.client.search_index.word_search(question, [uuid.UUID(self.id)], limit=50)
        return sorted(passage.text for passage in found)
