"""A hub administrator removes a member; a hub's last active hub administrator stays a member."""

import logging
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient

from tests.api import add_first_system_administrator, add_user, auth_header, login, run_the_worker
from tests.hubs import add_member, create_hub, hub_roles, remove_member
from tests.test_chat import add_indexed_page, ask, sse_events, start_session


async def _hub_with_a_member(client: AsyncClient, hub_role: str = "viewer") -> dict:
    """A hub whose only hub administrator is its creator, with one more member of the given hub role."""
    creator = await add_first_system_administrator(client, "creator@example.com")
    token = await login(client, "creator@example.com")
    hub = await create_hub(client, token)
    member = await add_user(client, "member@example.com")
    await add_member(client, token, hub["id"], member["id"], hub_role)
    return {
        "hub_id": hub["id"],
        "creator": creator,
        "token": token,
        "member": member,
        "member_token": await login(client, "member@example.com"),
    }


async def test_a_removed_member_is_off_the_list_and_cannot_open_the_hub(client: AsyncClient):
    ctx = await _hub_with_a_member(client)
    hub_id, member_headers = ctx["hub_id"], auth_header(ctx["member_token"])
    assert (await client.get(f"/hubs/{hub_id}", headers=member_headers)).status_code == 200

    resp = await remove_member(client, ctx["token"], hub_id, ctx["member"]["id"])

    assert resp.status_code == 204, resp.text
    assert await hub_roles(client, ctx["token"], hub_id) == {ctx["creator"]["id"]: "admin"}
    assert (await client.get(f"/hubs/{hub_id}", headers=member_headers)).status_code == 403
    assert (await client.get(f"/hubs/{hub_id}/pages", headers=member_headers)).status_code == 403
    assert (await client.get("/hubs", headers=member_headers)).json() == []


async def test_removing_someone_who_is_not_a_member_is_not_found(client: AsyncClient):
    ctx = await _hub_with_a_member(client)
    outsider = await add_user(client, "outsider@example.com")

    resp = await remove_member(client, ctx["token"], ctx["hub_id"], outsider["id"])

    assert resp.status_code == 404, resp.text


@pytest.mark.parametrize("hub_role", ["viewer", "editor"])
async def test_only_a_hub_administrator_removes_a_member_not_even_themselves(client: AsyncClient, hub_role: str):
    ctx = await _hub_with_a_member(client, hub_role)
    hub_id, creator_id, member_id = ctx["hub_id"], ctx["creator"]["id"], ctx["member"]["id"]

    for user_id in (creator_id, member_id):
        resp = await remove_member(client, ctx["member_token"], hub_id, user_id)
        assert resp.status_code == 403, resp.text

    assert await hub_roles(client, ctx["token"], hub_id) == {creator_id: "admin", member_id: hub_role}


async def test_a_system_administrator_who_is_not_a_member_removes_nobody(client: AsyncClient):
    ctx = await _hub_with_a_member(client)
    outsider = await add_user(client, "sysadmin@example.com")
    promoted = await client.patch(
        f"/users/{outsider['id']}", headers=auth_header(ctx["token"]), json={"role": "admin"}
    )
    assert promoted.status_code == 200, promoted.text
    outsider_token = await login(client, "sysadmin@example.com")

    resp = await remove_member(client, outsider_token, ctx["hub_id"], ctx["member"]["id"])

    assert resp.status_code == 403, resp.text
    assert ctx["member"]["id"] in await hub_roles(client, ctx["token"], ctx["hub_id"])


async def test_a_hubs_last_active_hub_administrator_cannot_be_removed_by_themselves(client: AsyncClient):
    ctx = await _hub_with_a_member(client)

    resp = await remove_member(client, ctx["token"], ctx["hub_id"], ctx["creator"]["id"])

    assert resp.status_code == 400, resp.text
    assert "last active hub administrator" in resp.json()["detail"]
    assert (await hub_roles(client, ctx["token"], ctx["hub_id"]))[ctx["creator"]["id"]] == "admin"


async def test_with_two_active_hub_administrators_one_removes_themselves_and_the_other_is_then_the_last(
    client: AsyncClient,
):
    ctx = await _hub_with_a_member(client, "admin")
    hub_id, token, creator_id, member_id = ctx["hub_id"], ctx["token"], ctx["creator"]["id"], ctx["member"]["id"]

    resp = await remove_member(client, token, hub_id, creator_id)

    assert resp.status_code == 204, resp.text
    assert (await client.get(f"/hubs/{hub_id}", headers=auth_header(token))).status_code == 403
    assert await hub_roles(client, ctx["member_token"], hub_id) == {member_id: "admin"}
    refused = await remove_member(client, ctx["member_token"], hub_id, member_id)
    assert refused.status_code == 400, refused.text


async def test_a_deactivated_hub_administrator_does_not_count_but_can_be_removed(client: AsyncClient):
    ctx = await _hub_with_a_member(client, "admin")
    hub_id, token, creator_id, member_id = ctx["hub_id"], ctx["token"], ctx["creator"]["id"], ctx["member"]["id"]
    deactivated = await client.patch(f"/users/{member_id}", headers=auth_header(token), json={"is_active": False})
    assert deactivated.status_code == 200, deactivated.text

    # The deactivated one remains, and still the active one is the last.
    refused = await remove_member(client, token, hub_id, creator_id)
    assert refused.status_code == 400, refused.text
    assert "last active hub administrator" in refused.json()["detail"]

    removed = await remove_member(client, token, hub_id, member_id)
    assert removed.status_code == 204, removed.text
    assert await hub_roles(client, token, hub_id) == {creator_id: "admin"}


async def test_a_removed_member_is_added_again_with_the_hub_role_given_then(client: AsyncClient):
    ctx = await _hub_with_a_member(client, "editor")
    hub_id, token, member_id = ctx["hub_id"], ctx["token"], ctx["member"]["id"]
    assert (await remove_member(client, token, hub_id, member_id)).status_code == 204

    await add_member(client, token, hub_id, member_id, "viewer")

    assert (await hub_roles(client, token, hub_id))[member_id] == "viewer"


async def test_removing_a_member_is_written_to_the_application_log(client: AsyncClient, caplog):
    ctx = await _hub_with_a_member(client)

    with caplog.at_level(logging.WARNING, logger="course_work.routers.hubs"):
        assert (await remove_member(client, ctx["token"], ctx["hub_id"], ctx["member"]["id"])).status_code == 204

    (record,) = [r for r in caplog.records if r.name == "course_work.routers.hubs"]
    assert record.levelno == logging.WARNING
    message = record.getMessage()
    assert ctx["member"]["id"] in message and ctx["hub_id"] in message and ctx["creator"]["id"] in message


async def test_a_member_removed_while_an_answer_is_arriving_gets_no_further_part_and_the_answer_is_not_kept(
    client: AsyncClient,
):
    creator = await add_first_system_administrator(client, "creator@example.com")
    token = await login(client, "creator@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "handbook text")
    member = await add_user(client, "member@example.com")
    member_token = await login(client, "member@example.com")
    await add_member(client, token, hub_id, member["id"], "viewer")
    session_id = await start_session(client, member_token, hub_id)

    with patch("course_work.services.rag.ai_retrieval.get_llm") as mock_get_llm:
        mock_llm = AsyncMock()

        async def mock_astream(msgs):
            yield type("Chunk", (), {"content": "First"})()
            assert (await remove_member(client, token, hub_id, member["id"])).status_code == 204
            yield type("Chunk", (), {"content": " second"})()
            yield type("Chunk", (), {"content": " third"})()

        mock_llm.astream = mock_astream
        mock_get_llm.return_value = mock_llm
        resp = await client.post(
            f"/chat/sessions/{session_id}/messages",
            headers={**auth_header(member_token), "Accept": "text/event-stream"},
            json={"content": "handbook text"},
        )

    events = sse_events(resp.text)
    assert [e["type"] for e in events] == ["sources", "token", "error"]
    assert events[1]["content"] == "First"
    assert events[2]["content"] == "You no longer have access to this hub"

    # Back as a member, the person finds the question without the unfinished answer.
    await add_member(client, token, hub_id, member["id"], "viewer")
    kept = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(member_token))
    assert [(m["role"], m["content"]) for m in kept.json()["messages"]] == [("user", "handbook text")]
    assert creator["id"] in await hub_roles(client, token, hub_id)


async def test_lowering_a_hub_role_does_not_stop_an_answer_that_is_arriving(client: AsyncClient):
    await add_first_system_administrator(client, "creator@example.com")
    token = await login(client, "creator@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "handbook text")
    member = await add_user(client, "member@example.com")
    member_token = await login(client, "member@example.com")
    await add_member(client, token, hub_id, member["id"], "editor")
    session_id = await start_session(client, member_token, hub_id)

    with patch("course_work.services.rag.ai_retrieval.get_llm") as mock_get_llm:
        mock_llm = AsyncMock()

        async def mock_astream(msgs):
            yield type("Chunk", (), {"content": "First"})()
            await add_member(client, token, hub_id, member["id"], "viewer")
            yield type("Chunk", (), {"content": " second"})()

        mock_llm.astream = mock_astream
        mock_get_llm.return_value = mock_llm
        resp = await client.post(
            f"/chat/sessions/{session_id}/messages",
            headers={**auth_header(member_token), "Accept": "text/event-stream"},
            json={"content": "handbook text"},
        )

    assert [e["type"] for e in sse_events(resp.text)] == ["sources", "token", "token", "done"]


async def test_a_removed_members_chat_session_is_out_of_reach_until_they_are_a_member_again(client: AsyncClient):
    await add_first_system_administrator(client, "creator@example.com")
    token = await login(client, "creator@example.com")
    hub_id, _ = await add_indexed_page(client, token, "Handbook", "handbook text")
    member = await add_user(client, "member@example.com")
    member_token = await login(client, "member@example.com")
    await add_member(client, token, hub_id, member["id"], "viewer")
    session_id = await start_session(client, member_token, hub_id)
    assert (await ask(client, member_token, session_id, "handbook text")).status_code == 200

    assert (await remove_member(client, token, hub_id, member["id"])).status_code == 204
    assert (
        await client.get(f"/chat/sessions/{session_id}", headers=auth_header(member_token))
    ).status_code == 404

    await add_member(client, token, hub_id, member["id"], "viewer")
    kept = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(member_token))
    assert [(m["role"], m["content"]) for m in kept.json()["messages"]] == [
        ("user", "handbook text"),
        ("assistant", "Answer"),
    ]


@pytest.mark.parametrize(
    "filename, content_type, data",
    [
        ("pic.png", "image/png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 16),
        ("notes.pdf", "application/pdf", b"%PDF-1.4\n%notes"),
    ],
)
async def test_a_removed_member_gets_no_attachment_bytes_on_their_very_next_request(
    client: AsyncClient, filename: str, content_type: str, data: bytes
):
    ctx = await _hub_with_a_member(client)
    hub_id, token, member_headers = ctx["hub_id"], ctx["token"], auth_header(ctx["member_token"])
    page = await client.post(
        f"/hubs/{hub_id}/pages", headers=auth_header(token), json={"title": "Plan", "content": "text"}
    )
    assert page.status_code == 201, page.text
    attachments_url = f"/hubs/{hub_id}/pages/{page.json()['id']}/attachments"
    uploaded = await client.post(
        attachments_url, headers=auth_header(token), files={"file": (filename, data, content_type)}
    )
    assert uploaded.status_code == 201, uploaded.text
    attachment_id = uploaded.json()["id"]
    await run_the_worker(client)
    # The link the member's browser used, copied while they were a member.
    copied_link = f"{attachments_url}/{attachment_id}/download"
    fetched = await client.get(copied_link, headers=member_headers)
    assert fetched.status_code == 200 and fetched.content == data

    assert (await remove_member(client, token, hub_id, ctx["member"]["id"])).status_code == 204

    refusals = {
        "with the session": await client.get(copied_link, headers=member_headers),
        # A copy the browser kept is not confirmed as good either.
        "asking whether the kept copy is still good": await client.get(
            copied_link, headers={**member_headers, "If-None-Match": fetched.headers.get("etag", "*")}
        ),
        "with no session": await client.get(copied_link),
        # What a signed link used to be: no such route is left to follow.
        "through a signed link": await client.get(
            f"/attachments/{attachment_id}/signed?expires=9999999999&signature=00"
        ),
    }
    assert {how: r.status_code for how, r in refusals.items()} == {
        "with the session": 403,
        "asking whether the kept copy is still good": 403,
        "with no session": 401,
        "through a signed link": 404,
    }
    for how, refusal in refusals.items():
        assert data not in refusal.content, how
