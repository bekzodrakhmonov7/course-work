"""Moving a page under another page or to the top of the hub, over HTTP.

Who may move a page is in tests/test_who_moves_and_deletes_a_page.py; the rules of the tree are in tests/test_pages.py.
"""

import asyncio
import uuid

from httpx import AsyncClient, Response

from tests.api import add_first_system_administrator, auth_header, login
from tests.hubs import create_hub


async def _hub(client: AsyncClient) -> tuple[str, str]:
    """A hub and the token of its hub administrator."""
    await add_first_system_administrator(client, "admin@example.com")
    token = await login(client, "admin@example.com")
    return (await create_hub(client, token))["id"], token


async def _create(client: AsyncClient, token: str, hub_id: str, title: str, content: str = "") -> str:
    resp = await client.post(f"/hubs/{hub_id}/pages", headers=auth_header(token), json={"title": title, "content": content})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _move(client: AsyncClient, token: str, hub_id: str, page_id: str, parent_id: str | None) -> Response:
    return await client.patch(f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token), json={"parent_id": parent_id})


async def _parents(client: AsyncClient, token: str, hub_id: str) -> dict[str, str | None]:
    resp = await client.get(f"/hubs/{hub_id}/pages", headers=auth_header(token))
    assert resp.status_code == 200, resp.text
    return {page["id"]: page["parent_id"] for page in resp.json()}


async def test_two_moves_sent_at_once_that_would_put_each_page_under_the_other_end_with_one_refused_and_no_cycle(
    client: AsyncClient,
):
    hub_id, token = await _hub(client)

    # Several pairs, so that a race lost by chance once cannot hide one won by chance.
    for round_ in range(5):
        first = await _create(client, token, hub_id, f"First {round_}")
        second = await _create(client, token, hub_id, f"Second {round_}")

        answers = await asyncio.gather(
            _move(client, token, hub_id, first, second),
            _move(client, token, hub_id, second, first),
        )

        assert sorted(answer.status_code for answer in answers) == [200, 400], [a.text for a in answers]
        refused = next(answer for answer in answers if answer.status_code == 400)
        assert refused.json()["detail"] == "Cannot set a descendant page as parent"
        parents = await _parents(client, token, hub_id)
        assert {parents[first], parents[second]} in ({second, None}, {first, None})


async def test_moving_adds_no_version_and_changes_no_answer(client: AsyncClient):
    hub_id, token = await _hub(client)
    shelf = await _create(client, token, hub_id, "Shelf")
    book = await _create(client, token, hub_id, "Book", "<p>The kettle boils at noon.</p>")
    found_before = await client.search_index.search("The kettle boils at noon.", [uuid.UUID(hub_id)])

    assert (await _move(client, token, hub_id, book, shelf)).status_code == 200

    versions = await client.get(f"/hubs/{hub_id}/pages/{book}/versions", headers=auth_header(token))
    assert [version["version_number"] for version in versions.json()] == [1]
    found_after = await client.search_index.search("The kettle boils at noon.", [uuid.UUID(hub_id)])
    assert found_before
    # The same passages, not ones written again: the search index was not told about the move.
    assert [(p.id, p.text) for p in found_after] == [(p.id, p.text) for p in found_before]
