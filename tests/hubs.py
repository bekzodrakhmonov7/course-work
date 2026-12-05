
"""The one way the backend tests create a hub, give a hub role and read a hub's members over HTTP."""

from httpx import AsyncClient, Response

from tests.api import auth_header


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
