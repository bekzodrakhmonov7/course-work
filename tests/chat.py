import json

from httpx import AsyncClient, Response

from tests.api import auth_header, run_the_worker
from tests.hubs import create_hub


async def start_session(client: AsyncClient, token: str, hub_id: str, title: str | None = None) -> str:
    response = await client.post(
        "/chat/sessions", headers=auth_header(token), json={"hub_id": hub_id, "title": title}
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def add_indexed_page(client: AsyncClient, token: str, title: str, text: str) -> tuple[str, str]:
    """Create a hub with one page; the page is in the search index when this returns."""
    hub_id = (await create_hub(client, token, f"{title} hub"))["id"]
    page_resp = await client.post(
        f"/hubs/{hub_id}/pages", headers=auth_header(token), json={"title": title, "content": text}
    )
    assert page_resp.status_code == 201, page_resp.text
    await run_the_worker(client)
    return hub_id, page_resp.json()["id"]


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


async def rename_session(client: AsyncClient, token: str, session_id: str, title: object) -> Response:
    return await client.patch(f"/chat/sessions/{session_id}", headers=auth_header(token), json={"title": title})
