"""The one way the backend tests create a hub, give a hub role and read a hub's members over HTTP."""

from httpx import AsyncClient, Response

from tests.api import (
    WikiClient,
    add_first_system_administrator,
    add_user,
    auth_header,
    login,
    set_active,
    signed_in_first_system_administrator,
    signed_in_system_administrator,
    token_of,
)
from tests.pages import create_page


async def assign_member(client: AsyncClient, token: str, hub_id: str, user_id: str, role: str) -> Response:
    """`token`'s user gives the user a hub role in the hub; returns the response, accepted or refused."""
    return await client.post(
        f"/hubs/{hub_id}/members",
        headers=auth_header(token),
        json={"user_id": user_id, "role": role},
    )


async def assign_member_by_email(client: AsyncClient, token: str, hub_id: str, email: str, role: str) -> Response:
    """`token`'s user gives a hub role in the hub to the user with this email address; returns the response."""
    return await client.post(
        f"/hubs/{hub_id}/members",
        headers=auth_header(token),
        json={"email": email, "role": role},
    )


async def add_member(client: AsyncClient, token: str, hub_id: str, user_id: str, role: str) -> None:
    """`assign_member` that must be accepted."""
    response = await assign_member(client, token, hub_id, user_id, role)
    assert response.status_code == 200, response.text


async def remove_member(client: AsyncClient, token: str, hub_id: str, user_id: str) -> Response:
    """`token`'s user removes the member from the hub; returns the response, accepted or refused."""
    return await client.delete(
        f"/hubs/{hub_id}/members/{user_id}", headers=auth_header(token)
    )


async def hub_roles(client: AsyncClient, token: str, hub_id: str) -> dict[str, str]:
    """The hub's list of members, as a hub administrator gets it: hub role by user."""
    response = await client.get(f"/hubs/{hub_id}/members", headers=auth_header(token))
    assert response.status_code == 200, response.text
    return {m["user_id"]: m["role"] for m in response.json()}


async def create_hub(
    client: AsyncClient,
    token: str,
    name: str = "Hub",
    *,
    hub_administrator_id: str | None = None,
    description: str | None = None,
    **models,
) -> dict:
    """`token`'s user, a system administrator, creates a hub; returns the hub.

    The hub administrator is the user named by `hub_administrator_id`, or the creator when none is named. `models`
    are the hub's model policy and embedding model (`policy`, `embedding_model`), which only the creation sets.
    """
    headers = auth_header(token)
    if hub_administrator_id is None:
        me = await client.get("/auth/me", headers=headers)
        assert me.status_code == 200, me.text
        hub_administrator_id = me.json()["id"]
    response = await client.post(
        "/hubs",
        headers=headers,
        json={"name": name, "description": description, "hub_administrator_id": hub_administrator_id, **models},
    )
    assert response.status_code == 201, response.text
    return response.json()


async def starter_hub_id(client: AsyncClient, token: str) -> str:
    """The hub the first registered user is a member of from the start."""
    return (await client.get("/hubs", headers=auth_header(token))).json()[0]["id"]


async def hub_with_a_page(client: AsyncClient) -> tuple[str, str, str]:
    """Helper: create a system administrator, a hub, and a page. Returns (hub_id, page_id, token)."""
    await add_first_system_administrator(client, "owner@example.com")
    token = await login(client, "owner@example.com")
    hub_id = (await create_hub(client, token, "Upload Hub"))["id"]
    return hub_id, await create_page(client, token, hub_id, "Upload Page", content="initial"), token


async def hub_with_members(client: AsyncClient) -> dict:
    """Shared helper: admin + hub + editor + viewer + outsider. Returns ids/tokens."""
    await add_first_system_administrator(client, "admin@example.com")
    admin_token = await login(client, "admin@example.com")
    editor = await add_user(client, "editor@example.com")
    viewer = await add_user(client, "viewer@example.com")
    outsider = await add_user(client, "outsider@example.com")

    hub_id = (await create_hub(client, admin_token, "Member Hub"))["id"]

    for user, role in [(editor, "editor"), (viewer, "viewer")]:
        await add_member(client, admin_token, hub_id, user["id"], role)

    return {
        "hub_id": hub_id,
        "admin_token": admin_token,
        "editor_token": await login(client, "editor@example.com"),
        "viewer_token": await login(client, "viewer@example.com"),
        "outsider_token": await login(client, "outsider@example.com"),
    }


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


async def hub_without_an_active_hub_administrator(client: AsyncClient) -> dict:
    """A hub whose only hub administrator was deactivated, and a system administrator who is not a member of it."""
    first, first_token = await signed_in_first_system_administrator(client)
    former, former_token = await signed_in_system_administrator(client, "former@example.com")
    hub = await create_hub(client, former_token, "Abandoned")
    await set_active(client, first_token, former["id"], False)
    return {"hub_id": hub["id"], "first": first, "first_token": first_token, "former": former}


async def name_hub_administrator(client: AsyncClient, token: str, hub_id: str, user_id: str):
    return await client.post(
        f"/admin/hubs/{hub_id}/hub-administrator", headers=auth_header(token), json={"user_id": user_id}
    )


async def archive(client: AsyncClient, token: str, hub_id: str) -> Response:
    """`token`'s user archives the hub; returns the response, accepted or refused."""
    return await client.post(f"/admin/hubs/{hub_id}/archive", headers=auth_header(token))


async def bring_back(client: AsyncClient, token: str, hub_id: str) -> Response:
    """`token`'s user brings the archived hub back; returns the response, accepted or refused."""
    return await client.post(f"/admin/hubs/{hub_id}/bring-back", headers=auth_header(token))


STARTER_HUB = "Starter Hub"


async def hub_directory(client: AsyncClient, token: str) -> dict[str, dict]:
    """The hub directory as `token`'s user gets it, by hub name."""
    resp = await client.get("/admin/hubs", headers=auth_header(token))
    assert resp.status_code == 200, resp.text
    return {entry["name"]: entry for entry in resp.json()}


class HubOverHttp:
    """A hub of the first system administrator, its hub administrator, with an editor and a viewer."""

    def __init__(self, client: WikiClient, hub_id: str, admin: dict, editor: dict, viewer: dict):
        self.client, self.id = client, hub_id
        self.admin, self.editor, self.viewer = admin, editor, viewer

    async def create(self, content: str) -> str:
        return await create_page(self.client, token_of(self.editor), self.id, "Notes", content=content)

    async def save(self, page_id: str, content: str) -> None:
        saved = await self.client.patch(
            f"/hubs/{self.id}/pages/{page_id}", headers=self.editor, json={"content": content}
        )
        assert saved.status_code == 200, saved.text

    async def page(self, page_id: str, headers: dict) -> dict:
        read = await self.client.get(f"/hubs/{self.id}/pages/{page_id}", headers=headers)
        assert read.status_code == 200, read.text
        return read.json()

    async def versions(self, page_id: str, headers: dict) -> list[dict]:
        listed = await self.client.get(f"/hubs/{self.id}/pages/{page_id}/versions", headers=headers)
        assert listed.status_code == 200, listed.text
        return listed.json()

    async def states(self, page_id: str, headers: dict) -> list[tuple[int, str]]:
        """Each version of the page, newest first, with the state of its index status."""
        return [(v["version_number"], v["index_status"]["state"]) for v in await self.versions(page_id, headers)]

    def attachments_url(self, page_id: str) -> str:
        return f"/hubs/{self.id}/pages/{page_id}/attachments"

    async def upload(self, page_id: str, name: str, data: bytes) -> dict:
        uploaded = await self.client.post(
            self.attachments_url(page_id), headers=self.editor, files={"file": (name, data)}
        )
        assert uploaded.status_code == 201, uploaded.text
        return uploaded.json()

    async def attachments(self, page_id: str, headers: dict) -> list[dict]:
        listed = await self.client.get(self.attachments_url(page_id), headers=headers)
        assert listed.status_code == 200, listed.text
        return listed.json()

    async def attachment_versions(self, page_id: str, attachment_id: str, headers: dict) -> list[dict]:
        listed = await self.client.get(f"{self.attachments_url(page_id)}/{attachment_id}/versions", headers=headers)
        assert listed.status_code == 200, listed.text
        return listed.json()

    async def attachment_states(self, page_id: str, attachment_id: str, headers: dict) -> list[tuple[int, str]]:
        return [
            (v["version_number"], v["index_status"]["state"])
            for v in await self.attachment_versions(page_id, attachment_id, headers)
        ]


async def hub_with_editor(client: WikiClient, **models) -> HubOverHttp:
    """"Tea", created with `models` (`policy`, `embedding_model`) by the first system administrator, its hub
    administrator, with an editor and a viewer."""
    await add_first_system_administrator(client, "admin@example.com")
    token = await login(client, "admin@example.com")
    hub_id = (await create_hub(client, token, "Tea", **models))["id"]
    headers = {}
    for role in ("editor", "viewer"):
        user = await add_user(client, f"{role}@example.com")
        await add_member(client, token, hub_id, user["id"], role)
        headers[role] = auth_header(await login(client, f"{role}@example.com"))
    return HubOverHttp(client, hub_id, auth_header(token), headers["editor"], headers["viewer"])


async def archive_and_bring_back(hub: HubOverHttp, between=None) -> None:
    archived = await archive(hub.client, token_of(hub.admin), hub.id)
    assert archived.status_code == 200, archived.text
    if between is not None:
        await between()
    brought_back = await bring_back(hub.client, token_of(hub.admin), hub.id)
    assert brought_back.status_code == 200, brought_back.text
