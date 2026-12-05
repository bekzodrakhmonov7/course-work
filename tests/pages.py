from httpx import AsyncClient, Response

from tests.api import add_first_system_administrator, add_user, auth_header, login, run_the_worker
from tests.hubs import add_member, create_hub


async def hub_with_two_editors(client: AsyncClient) -> dict:
    """A hub whose hub administrator is "admin", with the editors Ann and Boris, the viewer Vic and the outsider Otto."""
    await add_first_system_administrator(client, "admin@example.com")
    admin = await login(client, "admin@example.com")
    hub_id = (await create_hub(client, admin, "Handbook"))["id"]
    tokens, ids = {"admin": admin}, {}
    for name, role in [("ann", "editor"), ("boris", "editor"), ("vic", "viewer"), ("otto", None)]:
        user = await add_user(client, f"{name}@example.com", full_name=name.capitalize())
        if role:
            await add_member(client, admin, hub_id, user["id"], role)
        tokens[name] = await login(client, f"{name}@example.com")
        ids[name] = user["id"]
    return {"hub_id": hub_id, "tokens": tokens, "ids": ids}


async def create_page(client: AsyncClient, token: str, hub_id: str, title: str, parent_id: str | None = None, content: str = "") -> str:
    resp = await client.post(
        f"/hubs/{hub_id}/pages",
        headers=auth_header(token),
        json={"title": title, "parent_id": parent_id, "content": content},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def attach(
    client: AsyncClient, token: str, hub_id: str, page_id: str, filename: str = "notes.txt", data: bytes = b"some notes"
) -> str:
    """Upload the file and have the worker make it current; a name the page already has becomes the
    attachment's next version."""
    resp = await client.post(
        f"/hubs/{hub_id}/pages/{page_id}/attachments",
        headers=auth_header(token),
        files={"file": (filename, data, "text/plain")},
    )
    assert resp.status_code == 201, resp.text
    await run_the_worker(client)
    return resp.json()["id"]


async def delete_page(client: AsyncClient, token: str, hub_id: str, page_id: str) -> None:
    resp = await client.delete(f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token))
    assert resp.status_code == 204, resp.text


async def deleted_pages(client: AsyncClient, token: str, hub_id: str) -> Response:
    return await client.get(f"/hubs/{hub_id}/deleted-pages", headers=auth_header(token))


async def restore_page(client: AsyncClient, token: str, hub_id: str, page_id: str) -> Response:
    return await client.post(f"/hubs/{hub_id}/deleted-pages/{page_id}/restore", headers=auth_header(token))


async def page_titles(client: AsyncClient, token: str, hub_id: str) -> set[str]:
    resp = await client.get(f"/hubs/{hub_id}/pages", headers=auth_header(token))
    assert resp.status_code == 200, resp.text
    return {page["title"] for page in resp.json()}


async def delete_and_restore(hub, page_id: str, while_deleted=None) -> None:
    deleted = await hub.client.delete(f"/hubs/{hub.id}/pages/{page_id}", headers=hub.editor)
    assert deleted.status_code == 204, deleted.text
    if while_deleted is not None:
        await while_deleted()
    restored = await hub.client.post(f"/hubs/{hub.id}/deleted-pages/{page_id}/restore", headers=hub.editor)
    assert restored.status_code == 200, restored.text


async def move_page(client: AsyncClient, token: str, hub_id: str, page_id: str, parent_id: str | None) -> Response:
    return await client.patch(f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token), json={"parent_id": parent_id})


async def try_to_delete_page(client: AsyncClient, token: str, hub_id: str, page_id: str) -> Response:
    return await client.delete(f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token))
