import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from course_work.database import Base
from course_work.deps import get_db
from course_work.main import create_app


@pytest.fixture
async def client():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    testing_session = async_sessionmaker(engine, expire_on_commit=False)

    async def override_get_db():
        async with testing_session() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as test_client:
        yield test_client

    await engine.dispose()


async def register(client: AsyncClient, email: str, password: str = "long-secure-password") -> dict:
    response = await client.post(
        "/auth/register",
        json={"email": email, "password": password, "full_name": email.split("@")[0]},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def login(client: AsyncClient, email: str, password: str = "long-secure-password") -> str:
    response = await client.post("/auth/token", data={"username": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()["access_token"]


def auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def create_user(client: AsyncClient, token: str, email: str) -> dict:
    response = await client.post(
        "/users",
        headers=auth_header(token),
        json={"email": email, "password": "long-secure-password", "full_name": email.split("@")[0]},
    )
    assert response.status_code == 201, response.text
    return response.json()


COMMENTS_BASE = "/hubs/{hub_id}/pages/{page_id}/comments"


async def _setup_hub_with_members(client: AsyncClient) -> dict:
    """Create an admin, hub, editor, viewer, outsider, and a page. Return ids/tokens."""
    await register(client, "admin@example.com")
    admin_token = await login(client, "admin@example.com")
    editor = await create_user(client, admin_token, "editor@example.com")
    viewer = await create_user(client, admin_token, "viewer@example.com")
    outsider = await create_user(client, admin_token, "outsider@example.com")

    hub_resp = await client.post(
        "/hubs", headers=auth_header(admin_token), json={"name": "Discussion Hub"}
    )
    assert hub_resp.status_code == 201, hub_resp.text
    hub_id = hub_resp.json()["id"]

    for user, role in [(editor, "editor"), (viewer, "viewer")]:
        assign = await client.post(
            f"/hubs/{hub_id}/members",
            headers=auth_header(admin_token),
            json={"user_id": user["id"], "role": role},
        )
        assert assign.status_code == 200, assign.text

    page_resp = await client.post(
        f"/hubs/{hub_id}/pages",
        headers=auth_header(admin_token),
        json={"title": "Discuss", "content": "Body"},
    )
    assert page_resp.status_code == 201, page_resp.text
    page_id = page_resp.json()["id"]

    return {
        "hub_id": hub_id,
        "page_id": page_id,
        "admin_token": admin_token,
        "editor_token": await login(client, "editor@example.com"),
        "viewer_token": await login(client, "viewer@example.com"),
        "outsider_token": await login(client, "outsider@example.com"),
        "editor_id": editor["id"],
        "viewer_id": viewer["id"],
        "admin_id": (await client.get("/auth/me", headers=auth_header(admin_token))).json()["id"],
    }


async def test_create_top_level_comment(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    url = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])

    resp = await client.post(
        url,
        headers=auth_header(ctx["viewer_token"]),
        json={"body": "**Hello** world"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["body"] == "**Hello** world"
    assert body["parent_comment_id"] is None
    assert body["page_id"] == ctx["page_id"]
    assert body["created_by"]["email"] == "viewer@example.com"
    assert body["created_by"]["full_name"] == "viewer"


async def test_create_nested_reply(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    url = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])

    top = await client.post(
        url, headers=auth_header(ctx["editor_token"]), json={"body": "Top"}
    )
    assert top.status_code == 201
    top_id = top.json()["id"]

    reply = await client.post(
        url,
        headers=auth_header(ctx["viewer_token"]),
        json={"body": "Reply", "parent_comment_id": top_id},
    )
    assert reply.status_code == 201, reply.text
    assert reply.json()["parent_comment_id"] == top_id


async def test_list_comments_flat_and_ordered(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    url = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])

    c1 = await client.post(url, headers=auth_header(ctx["editor_token"]), json={"body": "first"})
    c2 = await client.post(url, headers=auth_header(ctx["viewer_token"]), json={"body": "second"})
    assert c1.status_code == 201 and c2.status_code == 201

    listed = await client.get(url, headers=auth_header(ctx["editor_token"]))
    assert listed.status_code == 200
    items = listed.json()
    assert [c["body"] for c in items] == ["first", "second"]
    assert all("created_by" in c for c in items)


async def test_edit_own_comment(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    url = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])

    created = await client.post(
        url, headers=auth_header(ctx["editor_token"]), json={"body": "original"}
    )
    cid = created.json()["id"]

    updated = await client.patch(
        f"{url}/{cid}",
        headers=auth_header(ctx["editor_token"]),
        json={"body": "edited"},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["body"] == "edited"


async def test_edit_other_user_comment_forbidden(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    url = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])

    created = await client.post(
        url, headers=auth_header(ctx["editor_token"]), json={"body": "editor's"}
    )
    cid = created.json()["id"]

    # Viewer attempts to edit editor's comment.
    resp = await client.patch(
        f"{url}/{cid}",
        headers=auth_header(ctx["viewer_token"]),
        json={"body": "hijack"},
    )
    assert resp.status_code == 403


async def test_admin_cannot_edit_others_comment(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    url = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])

    created = await client.post(
        url, headers=auth_header(ctx["editor_token"]), json={"body": "editor's"}
    )
    cid = created.json()["id"]

    # Admin can moderate (delete) but must NOT edit another user's comment.
    resp = await client.patch(
        f"{url}/{cid}",
        headers=auth_header(ctx["admin_token"]),
        json={"body": "admin rewrite"},
    )
    assert resp.status_code == 403
    # Original body unchanged.
    listed = await client.get(url, headers=auth_header(ctx["admin_token"]))
    assert next(c["body"] for c in listed.json() if c["id"] == cid) == "editor's"


async def test_editor_cannot_edit_others_comment(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    url = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])

    created = await client.post(
        url, headers=auth_header(ctx["viewer_token"]), json={"body": "viewer's"}
    )
    cid = created.json()["id"]

    # Editor can moderate (delete) but must NOT edit another user's comment.
    resp = await client.patch(
        f"{url}/{cid}",
        headers=auth_header(ctx["editor_token"]),
        json={"body": "editor rewrite"},
    )
    assert resp.status_code == 403


async def test_delete_own_comment_cascades_replies(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    url = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])

    top = await client.post(url, headers=auth_header(ctx["editor_token"]), json={"body": "top"})
    top_id = top.json()["id"]
    reply = await client.post(
        url,
        headers=auth_header(ctx["viewer_token"]),
        json={"body": "reply", "parent_comment_id": top_id},
    )
    reply_id = reply.json()["id"]

    deleted = await client.delete(f"{url}/{top_id}", headers=auth_header(ctx["editor_token"]))
    assert deleted.status_code == 204

    listed = await client.get(url, headers=auth_header(ctx["editor_token"]))
    bodies = [c["id"] for c in listed.json()]
    assert top_id not in bodies
    assert reply_id not in bodies  # cascaded


async def test_admin_moderates_other_user_comment(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    url = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])

    created = await client.post(
        url, headers=auth_header(ctx["viewer_token"]), json={"body": "spammy"}
    )
    cid = created.json()["id"]

    # Viewer (non-author attempt via DELETE is the same endpoint, but viewer *is* author here).
    # Use editor (moderator) to delete viewer's comment.
    resp = await client.delete(f"{url}/{cid}", headers=auth_header(ctx["editor_token"]))
    assert resp.status_code == 204

    listed = await client.get(url, headers=auth_header(ctx["editor_token"]))
    assert all(c["id"] != cid for c in listed.json())


async def test_viewer_cannot_moderate_others_comment(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    url = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])

    created = await client.post(
        url, headers=auth_header(ctx["editor_token"]), json={"body": "editor's"}
    )
    cid = created.json()["id"]

    resp = await client.delete(f"{url}/{cid}", headers=auth_header(ctx["viewer_token"]))
    assert resp.status_code == 403


async def test_non_member_cannot_comment(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    url = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])

    resp = await client.post(
        url, headers=auth_header(ctx["outsider_token"]), json={"body": "intrusion"}
    )
    assert resp.status_code == 403


async def test_non_member_cannot_list(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    url = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])

    resp = await client.get(url, headers=auth_header(ctx["outsider_token"]))
    assert resp.status_code == 403


async def test_parent_comment_from_other_page_rejected(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    # Create a second page in the same hub.
    second_page = await client.post(
        f"/hubs/{ctx['hub_id']}/pages",
        headers=auth_header(ctx["admin_token"]),
        json={"title": "Other Page", "content": "x"},
    )
    other_page_id = second_page.json()["id"]

    url_a = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])
    url_b = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=other_page_id)

    top = await client.post(url_a, headers=auth_header(ctx["editor_token"]), json={"body": "p"})
    top_id = top.json()["id"]

    # Reply on page B referencing a comment from page A.
    resp = await client.post(
        url_b,
        headers=auth_header(ctx["editor_token"]),
        json={"body": "cross", "parent_comment_id": top_id},
    )
    assert resp.status_code == 400


async def test_markdown_body_preserved_verbatim(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    url = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])
    md = "# Title\n\n- item\n\n**bold** and `code`"
    resp = await client.post(url, headers=auth_header(ctx["editor_token"]), json={"body": md})
    assert resp.status_code == 201
    assert resp.json()["body"] == md

    listed = await client.get(url, headers=auth_header(ctx["editor_token"]))
    assert listed.json()[0]["body"] == md


async def test_empty_body_rejected(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    url = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])
    resp = await client.post(url, headers=auth_header(ctx["editor_token"]), json={"body": ""})
    assert resp.status_code == 422


async def test_404_on_missing_comment(client: AsyncClient):
    ctx = await _setup_hub_with_members(client)
    url = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])
    import uuid as _uuid

    missing = _uuid.uuid4()
    resp = await client.get(url, headers=auth_header(ctx["editor_token"]))
    assert resp.status_code == 200  # list still works
    patch = await client.patch(
        f"{url}/{missing}", headers=auth_header(ctx["editor_token"]), json={"body": "x"}
    )
    assert patch.status_code == 404
    delete = await client.delete(f"{url}/{missing}", headers=auth_header(ctx["editor_token"]))
    assert delete.status_code == 404


async def test_comment_depth_limit_3_levels_ok(client: AsyncClient):
    """L1 -> L2 -> L3 should all succeed."""
    ctx = await _setup_hub_with_members(client)
    url = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])

    l1 = await client.post(url, headers=auth_header(ctx["editor_token"]), json={"body": "l1"})
    assert l1.status_code == 201
    l1_id = l1.json()["id"]

    l2 = await client.post(url, headers=auth_header(ctx["editor_token"]), json={"body": "l2", "parent_comment_id": l1_id})
    assert l2.status_code == 201
    l2_id = l2.json()["id"]

    l3 = await client.post(url, headers=auth_header(ctx["editor_token"]), json={"body": "l3", "parent_comment_id": l2_id})
    assert l3.status_code == 201


async def test_comment_depth_exceeds_3_rejected(client: AsyncClient):
    """Replying to a level-3 comment (depth=2) should return 400."""
    ctx = await _setup_hub_with_members(client)
    url = COMMENTS_BASE.format(hub_id=ctx["hub_id"], page_id=ctx["page_id"])

    l1 = await client.post(url, headers=auth_header(ctx["editor_token"]), json={"body": "l1"})
    l1_id = l1.json()["id"]
    l2 = await client.post(url, headers=auth_header(ctx["editor_token"]), json={"body": "l2", "parent_comment_id": l1_id})
    l2_id = l2.json()["id"]
    l3 = await client.post(url, headers=auth_header(ctx["editor_token"]), json={"body": "l3", "parent_comment_id": l2_id})
    l3_id = l3.json()["id"]

    l4 = await client.post(
        url,
        headers=auth_header(ctx["editor_token"]),
        json={"body": "l4", "parent_comment_id": l3_id},
    )
    assert l4.status_code == 400
    assert "depth limit" in l4.json()["detail"].lower()


