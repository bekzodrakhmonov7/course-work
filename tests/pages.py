from httpx import AsyncClient, Response

from tests.api import auth_header, run_the_worker, token_of


async def create_page(client: AsyncClient, token: str, hub_id: str, title: str, parent_id: str | None = None, content: str = "") -> str:
    """`token`'s user creates a page in the hub; its id."""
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
    """`try_to_delete_page` that must be accepted."""
    resp = await try_to_delete_page(client, token, hub_id, page_id)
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
    await delete_page(hub.client, token_of(hub.editor), hub.id, page_id)
    if while_deleted is not None:
        await while_deleted()
    restored = await restore_page(hub.client, token_of(hub.editor), hub.id, page_id)
    assert restored.status_code == 200, restored.text


async def move_page(client: AsyncClient, token: str, hub_id: str, page_id: str, parent_id: str | None) -> Response:
    return await client.patch(f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token), json={"parent_id": parent_id})


async def try_to_delete_page(client: AsyncClient, token: str, hub_id: str, page_id: str) -> Response:
    """`token`'s user deletes the page; returns the response, accepted or refused."""
    return await client.delete(f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token))
