"""Moving a page under another page or to the top of the hub, over HTTP.

Who may move a page is in tests/test_who_moves_and_deletes_a_page.py; the rules of the tree are in tests/test_pages.py.
"""

import asyncio
import uuid

from httpx import AsyncClient

from tests.api import add_first_system_administrator, auth_header, login, run_the_worker
from tests.hubs import create_hub
from tests.pages import move_page, try_to_delete_page


async def _hub(client: AsyncClient) -> tuple[str, str]:
    """A hub and the token of its hub administrator."""
    await add_first_system_administrator(client, "admin@example.com")
    token = await login(client, "admin@example.com")
    return (await create_hub(client, token))["id"], token


async def _create(client: AsyncClient, token: str, hub_id: str, title: str, content: str = "") -> str:
    resp = await client.post(f"/hubs/{hub_id}/pages", headers=auth_header(token), json={"title": title, "content": content})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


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
            move_page(client, token, hub_id, first, second),
            move_page(client, token, hub_id, second, first),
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
    await run_the_worker(client)
    found_before = await client.search_index.search("The kettle boils at noon.", [uuid.UUID(hub_id)])

    assert (await move_page(client, token, hub_id, book, shelf)).status_code == 200
    await run_the_worker(client)

    versions = await client.get(f"/hubs/{hub_id}/pages/{book}/versions", headers=auth_header(token))
    assert [version["version_number"] for version in versions.json()] == [1]
    found_after = await client.search_index.search("The kettle boils at noon.", [uuid.UUID(hub_id)])
    assert found_before
    # The same passages, not ones written again: the search index was not told about the move.
    assert [(p.id, p.text) for p in found_after] == [(p.id, p.text) for p in found_before]


async def _deleted_pages(client: AsyncClient, token: str, hub_id: str) -> list[dict]:
    resp = await client.get(f"/hubs/{hub_id}/deleted-pages", headers=auth_header(token))
    assert resp.status_code == 200, resp.text
    return resp.json()


async def test_a_move_under_a_page_and_the_deletion_of_that_page_sent_at_once_leave_no_page_in_view_under_a_deleted_one(
    client: AsyncClient,
):
    hub_id, token = await _hub(client)

    for round_ in range(5):
        shelf = await _create(client, token, hub_id, f"Shelf {round_}")
        book = await _create(client, token, hub_id, f"Book {round_}")

        moved, deleted = await asyncio.gather(
            move_page(client, token, hub_id, book, shelf),
            try_to_delete_page(client, token, hub_id, shelf),
        )

        assert deleted.status_code == 204, deleted.text
        parents = await _parents(client, token, hub_id)
        # Every page in view stands at the top or under a page in view.
        assert all(parent is None or parent in parents for parent in parents.values()), parents
        [deletion] = [entry for entry in await _deleted_pages(client, token, hub_id) if entry["id"] == shelf]
        if book in parents:
            # Deleted first: the shelf was no longer a place for the book, which stays at the top.
            assert (moved.status_code, moved.json()["detail"]) == (404, "Parent page not found in this hub")
            assert parents[book] is None
            assert deletion["pages_under"] == 0
        else:
            # Moved first: the book went with the shelf. The move answers with the page, or, when the deletion came
            # between the move and the reading of the page for its answer, that the page is no longer found.
            assert moved.status_code == 200 or (moved.status_code, moved.json()["detail"]) == (404, "Page not found")
            assert deletion["pages_under"] == 1


async def test_a_move_out_of_a_page_and_the_deletion_of_that_page_sent_at_once_delete_only_what_is_under_it(
    client: AsyncClient,
):
    hub_id, token = await _hub(client)

    for round_ in range(5):
        shelf = await _create(client, token, hub_id, f"Shelf {round_}")
        book = await _create(client, token, hub_id, f"Book {round_}")
        assert (await move_page(client, token, hub_id, book, shelf)).status_code == 200

        moved, deleted = await asyncio.gather(
            move_page(client, token, hub_id, book, None),
            try_to_delete_page(client, token, hub_id, shelf),
        )

        assert deleted.status_code == 204, deleted.text
        parents = await _parents(client, token, hub_id)
        entries = [entry for entry in await _deleted_pages(client, token, hub_id) if entry["id"] in (shelf, book)]
        # One deletion, listed once, by the page that was deleted.
        assert [entry["id"] for entry in entries] == [shelf], entries
        if moved.status_code == 200:
            # Moved first: the book stands at the top and the shelf went alone.
            assert parents[book] is None
            assert entries[0]["pages_under"] == 0
        else:
            # Deleted first: the book went with the shelf and is no longer moved.
            assert moved.status_code == 404, moved.text
            assert book not in parents
            assert entries[0]["pages_under"] == 1


async def test_a_refused_move_sent_with_a_new_title_and_content_saves_neither_under_its_own_child_or_another_hubs_page(
    client: AsyncClient,
):
    hub_id, token = await _hub(client)
    other_hub_id = (await create_hub(client, token, "Other"))["id"]
    shelf = await _create(client, token, hub_id, "Shelf", "<p>The shelf as it was.</p>")
    book = await _create(client, token, hub_id, "Book")
    assert (await move_page(client, token, hub_id, book, shelf)).status_code == 200
    elsewhere = await _create(client, token, other_hub_id, "Elsewhere")

    for parent_id, refusal in [
        (book, (400, "Cannot set a descendant page as parent")),
        (elsewhere, (404, "Parent page not found in this hub")),
    ]:
        resp = await client.patch(
            f"/hubs/{hub_id}/pages/{shelf}",
            headers=auth_header(token),
            json={"title": "Renamed", "content": "<p>New words.</p>", "parent_id": parent_id},
        )

        assert (resp.status_code, resp.json()["detail"]) == refusal
        page = (await client.get(f"/hubs/{hub_id}/pages/{shelf}", headers=auth_header(token))).json()
        assert (page["title"], page["content"], page["parent_id"]) == ("Shelf", "<p>The shelf as it was.</p>", None)
        versions = await client.get(f"/hubs/{hub_id}/pages/{shelf}/versions", headers=auth_header(token))
        assert [version["version_number"] for version in versions.json()] == [1]
