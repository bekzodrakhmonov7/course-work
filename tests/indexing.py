import asyncio
import uuid

from course_work.models import WorkState
from tests.api import WikiClient, add_first_system_administrator, auth_header, login
from tests.fakes import fake_embedding
from tests.hubs import create_hub


async def empty_hub(client: WikiClient) -> tuple[dict, str]:
    """The headers of a hub administrator and a hub of theirs, with nothing waiting to be indexed."""
    await add_first_system_administrator(client, "admin@example.com")
    token = await login(client, "admin@example.com")
    return auth_header(token), (await create_hub(client, token, "Tea"))["id"]


async def create_notes(client: WikiClient, headers: dict, hub_id: str, content: str) -> str:
    created = await client.post(f"/hubs/{hub_id}/pages", headers=headers, json={"title": "Notes", "content": content})
    assert created.status_code == 201, created.text
    return created.json()["id"]


async def save_notes(client: WikiClient, headers: dict, hub_id: str, page_id: str, content: str) -> None:
    saved = await client.patch(f"/hubs/{hub_id}/pages/{page_id}", headers=headers, json={"content": content})
    assert saved.status_code == 200, saved.text


async def worker_attempts(client: WikiClient) -> list[WorkState]:
    """Run the worker until nothing is due; what came of each piece of work it took."""
    attempts = []
    while (attempt := await client.worker.step()) is not None:
        attempts.append(attempt.state)
    return attempts


async def found_passages(client: WikiClient, hub_id: str) -> list[str]:
    """Every passage a question in the hub can be answered from."""
    return sorted(p.text for p in await client.search_index.search("anything", [uuid.UUID(hub_id)], limit=50))


class HeldEmbedding:
    """The fake embedding model, holding requests to embed passages once `hold` is called, until the test lets them go."""

    def __init__(self):
        self._inner = fake_embedding()
        self.embedded = 0
        self.asked = asyncio.Event()
        self.answer = asyncio.Event()
        self.answer.set()

    def hold(self) -> None:
        self.asked.clear()
        self.answer.clear()

    async def aembed_documents(self, texts):
        self.embedded += 1
        self.asked.set()
        await self.answer.wait()
        return await self._inner.aembed_documents(texts)

    async def aembed_query(self, query):
        return await self._inner.aembed_query(query)


OOLONG_PDF = b"%PDF-1.4\n|oolong"
