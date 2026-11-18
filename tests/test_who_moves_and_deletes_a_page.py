"""An editor moves and deletes only pages they created; a hub administrator moves and deletes any (ADR 0012).

Editing a page, creating a page and creating a child page under any page stay open to every editor.
"""

import uuid

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import update

from course_work.models import Page
from tests.api import add_first_system_administrator, add_user, auth_header, login
from tests.hubs import add_member, create_hub, remove_member


async def _hub_with_two_editors(client: AsyncClient) -> dict:
    """A hub with a hub administrator, the editors Ann and Bob, a viewer and an outsider; Ann created the page "Ann's"."""
    await add_first_system_administrator(client, "admin@example.com")
    admin_token = await login(client, "admin@example.com")
    hub_id = (await create_hub(client, admin_token))["id"]
    users = {}
    for name, role in [("ann", "editor"), ("bob", "editor"), ("viewer", "viewer"), ("outsider", None)]:
        users[name] = await add_user(client, f"{name}@example.com")
        if role:
            await add_member(client, admin_token, hub_id, users[name]["id"], role)
    tokens = {name: await login(client, f"{name}@example.com") for name in users}
    tokens["admin"] = admin_token
    anns = await _create(client, tokens["ann"], hub_id, "Ann's")
    return {"hub_id": hub_id, "users": users, "tokens": tokens, "anns": anns}


async def _create(client: AsyncClient, token: str, hub_id: str, title: str, parent_id: str | None = None) -> str:
    resp = await client.post(
        f"/hubs/{hub_id}/pages", headers=auth_header(token), json={"title": title, "parent_id": parent_id}
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _delete(client: AsyncClient, token: str, hub_id: str, page_id: str) -> Response:
    return await client.delete(f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token))


async def _move(client: AsyncClient, token: str, hub_id: str, page_id: str, parent_id: str | None) -> Response:
    return await client.patch(
        f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token), json={"parent_id": parent_id}
    )


async def _parent_of(client: AsyncClient, token: str, hub_id: str, page_id: str) -> str | None:
    resp = await client.get(f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token))
    assert resp.status_code == 200, resp.text
    return resp.json()["parent_id"]


async def _exists(client: AsyncClient, token: str, hub_id: str, page_id: str) -> bool:
    resp = await client.get(f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token))
    assert resp.status_code in (200, 404), resp.text
    return resp.status_code == 200


async def test_an_editor_deletes_a_page_they_created(client: AsyncClient):
    ctx = await _hub_with_two_editors(client)
    hub_id, ann = ctx["hub_id"], ctx["tokens"]["ann"]

    assert (await _delete(client, ann, hub_id, ctx["anns"])).status_code == 204

    assert not await _exists(client, ann, hub_id, ctx["anns"])


async def test_another_editor_may_not_delete_the_page_and_it_is_still_there(client: AsyncClient):
    ctx = await _hub_with_two_editors(client)
    hub_id, bob = ctx["hub_id"], ctx["tokens"]["bob"]

    resp = await _delete(client, bob, hub_id, ctx["anns"])

    assert resp.status_code == 403, resp.text
    assert await _exists(client, bob, hub_id, ctx["anns"])


async def test_a_hub_administrator_deletes_a_page_an_editor_created(client: AsyncClient):
    ctx = await _hub_with_two_editors(client)
    hub_id, admin = ctx["hub_id"], ctx["tokens"]["admin"]

    assert (await _delete(client, admin, hub_id, ctx["anns"])).status_code == 204

    assert not await _exists(client, admin, hub_id, ctx["anns"])


async def test_an_editor_moves_a_page_they_created_also_under_another_editors_page(client: AsyncClient):
    ctx = await _hub_with_two_editors(client)
    hub_id, ann = ctx["hub_id"], ctx["tokens"]["ann"]
    bobs = await _create(client, ctx["tokens"]["bob"], hub_id, "Bob's")

    moved = await _move(client, ann, hub_id, ctx["anns"], bobs)

    assert moved.status_code == 200, moved.text
    assert await _parent_of(client, ann, hub_id, ctx["anns"]) == bobs
    assert (await _move(client, ann, hub_id, ctx["anns"], None)).status_code == 200
    assert await _parent_of(client, ann, hub_id, ctx["anns"]) is None


async def test_another_editor_may_not_move_the_page(client: AsyncClient):
    ctx = await _hub_with_two_editors(client)
    hub_id, bob = ctx["hub_id"], ctx["tokens"]["bob"]
    bobs = await _create(client, bob, hub_id, "Bob's")

    resp = await _move(client, bob, hub_id, ctx["anns"], bobs)

    assert resp.status_code == 403, resp.text
    assert await _parent_of(client, bob, hub_id, ctx["anns"]) is None


async def test_a_hub_administrator_moves_a_page_an_editor_created(client: AsyncClient):
    ctx = await _hub_with_two_editors(client)
    hub_id, admin = ctx["hub_id"], ctx["tokens"]["admin"]
    bobs = await _create(client, ctx["tokens"]["bob"], hub_id, "Bob's")

    assert (await _move(client, admin, hub_id, ctx["anns"], bobs)).status_code == 200

    assert await _parent_of(client, admin, hub_id, ctx["anns"]) == bobs


async def test_an_editor_who_may_not_move_or_delete_the_page_still_saves_its_title_and_content(
    client: AsyncClient,
):
    ctx = await _hub_with_two_editors(client)
    hub_id, bob = ctx["hub_id"], ctx["tokens"]["bob"]

    saved = await client.patch(
        f"/hubs/{hub_id}/pages/{ctx['anns']}",
        headers=auth_header(bob),
        json={"title": "Ann's, edited by Bob", "content": "<p>Bob's words</p>"},
    )

    assert saved.status_code == 200, saved.text
    assert (saved.json()["title"], saved.json()["content"]) == ("Ann's, edited by Bob", "<p>Bob's words</p>")


async def test_a_refused_move_saves_nothing_sent_with_it(client: AsyncClient):
    ctx = await _hub_with_two_editors(client)
    hub_id, bob = ctx["hub_id"], ctx["tokens"]["bob"]

    resp = await client.patch(
        f"/hubs/{hub_id}/pages/{ctx['anns']}",
        headers=auth_header(bob),
        json={"title": "Renamed by Bob", "parent_id": None},
    )

    assert resp.status_code == 403, resp.text
    page = await client.get(f"/hubs/{hub_id}/pages/{ctx['anns']}", headers=auth_header(bob))
    assert page.json()["title"] == "Ann's"


async def test_an_editor_creates_a_child_page_under_another_editors_page(client: AsyncClient):
    ctx = await _hub_with_two_editors(client)
    hub_id, bob = ctx["hub_id"], ctx["tokens"]["bob"]

    child = await _create(client, bob, hub_id, "Bob's child", parent_id=ctx["anns"])

    assert await _parent_of(client, bob, hub_id, child) == ctx["anns"]


async def test_an_editor_deletes_their_page_with_another_editors_page_under_it_and_both_go(client: AsyncClient):
    ctx = await _hub_with_two_editors(client)
    hub_id, ann = ctx["hub_id"], ctx["tokens"]["ann"]
    bobs_child = await _create(client, ctx["tokens"]["bob"], hub_id, "Bob's child", parent_id=ctx["anns"])

    assert (await _delete(client, ann, hub_id, ctx["anns"])).status_code == 204

    assert not await _exists(client, ann, hub_id, ctx["anns"])
    assert not await _exists(client, ann, hub_id, bobs_child)


async def test_an_editor_moves_their_page_with_another_editors_page_under_it(client: AsyncClient):
    ctx = await _hub_with_two_editors(client)
    hub_id, ann = ctx["hub_id"], ctx["tokens"]["ann"]
    bobs_child = await _create(client, ctx["tokens"]["bob"], hub_id, "Bob's child", parent_id=ctx["anns"])
    shelf = await _create(client, ann, hub_id, "Shelf")

    assert (await _move(client, ann, hub_id, ctx["anns"], shelf)).status_code == 200

    assert await _parent_of(client, ann, hub_id, bobs_child) == ctx["anns"]
    assert await _parent_of(client, ann, hub_id, ctx["anns"]) == shelf


async def _lower_to_viewer(client: AsyncClient, ctx: dict) -> None:
    await add_member(client, ctx["tokens"]["admin"], ctx["hub_id"], ctx["users"]["ann"]["id"], "viewer")


async def _remove_from_the_hub(client: AsyncClient, ctx: dict) -> None:
    resp = await remove_member(client, ctx["tokens"]["admin"], ctx["hub_id"], ctx["users"]["ann"]["id"])
    assert resp.status_code == 204, resp.text


async def _deactivate(client: AsyncClient, ctx: dict) -> None:
    resp = await client.patch(
        f"/users/{ctx['users']['ann']['id']}", headers=auth_header(ctx["tokens"]["admin"]), json={"is_active": False}
    )
    assert resp.status_code == 200, resp.text


@pytest.mark.parametrize("what_became_of_the_creator", [_lower_to_viewer, _remove_from_the_hub, _deactivate])
async def test_a_page_whose_creator_is_no_longer_an_editor_is_moved_and_deleted_by_a_hub_administrator_only(
    client: AsyncClient, what_became_of_the_creator
):
    ctx = await _hub_with_two_editors(client)
    hub_id, tokens, anns = ctx["hub_id"], ctx["tokens"], ctx["anns"]
    shelf = await _create(client, tokens["bob"], hub_id, "Shelf")
    await what_became_of_the_creator(client, ctx)

    for who in ("ann", "bob"):
        assert (await _move(client, tokens[who], hub_id, anns, shelf)).status_code in (401, 403)
        assert (await _delete(client, tokens[who], hub_id, anns)).status_code in (401, 403)
    assert await _exists(client, tokens["admin"], hub_id, anns)

    assert (await _move(client, tokens["admin"], hub_id, anns, shelf)).status_code == 200
    assert (await _delete(client, tokens["admin"], hub_id, anns)).status_code == 204
    assert not await _exists(client, tokens["admin"], hub_id, anns)


async def test_a_page_with_no_recorded_creator_is_moved_and_deleted_by_hub_administrators_only(
    client: AsyncClient, sessions
):
    ctx = await _hub_with_two_editors(client)
    hub_id, tokens, anns = ctx["hub_id"], ctx["tokens"], ctx["anns"]
    shelf = await _create(client, tokens["ann"], hub_id, "Shelf")
    # The creator's account is gone: the page keeps no creator.
    async with sessions() as session:
        await session.execute(update(Page).where(Page.id == uuid.UUID(anns)).values(created_by_id=None))
        await session.commit()

    for who in ("ann", "bob"):
        assert (await _move(client, tokens[who], hub_id, anns, shelf)).status_code == 403
        assert (await _delete(client, tokens[who], hub_id, anns)).status_code == 403

    assert (await _move(client, tokens["admin"], hub_id, anns, shelf)).status_code == 200
    assert (await _delete(client, tokens["admin"], hub_id, anns)).status_code == 204


@pytest.mark.parametrize("who", ["viewer", "outsider"])
async def test_viewers_and_non_members_neither_move_nor_delete_a_page(client: AsyncClient, who: str):
    ctx = await _hub_with_two_editors(client)
    hub_id, token, anns = ctx["hub_id"], ctx["tokens"][who], ctx["anns"]

    assert (await _move(client, token, hub_id, anns, None)).status_code == 403
    assert (await _delete(client, token, hub_id, anns)).status_code == 403
    assert await _exists(client, ctx["tokens"]["ann"], hub_id, anns)


async def test_moving_or_deleting_a_page_that_is_not_there_is_not_found_for_any_editor(client: AsyncClient):
    ctx = await _hub_with_two_editors(client)
    hub_id, bob, missing = ctx["hub_id"], ctx["tokens"]["bob"], str(uuid.uuid4())

    assert (await _move(client, bob, hub_id, missing, None)).status_code == 404
    assert (await _delete(client, bob, hub_id, missing)).status_code == 404
