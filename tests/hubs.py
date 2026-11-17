"""The one way the backend tests create a hub over HTTP."""

from httpx import AsyncClient


async def create_hub(
    client: AsyncClient,
    token: str,
    name: str = "Hub",
    *,
    hub_administrator_id: str | None = None,
    description: str | None = None,
) -> dict:
    """`token`'s user, a system administrator, creates a hub; returns the hub.

    The hub administrator is the user named by `hub_administrator_id`, or the creator when none is named.
    """
    headers = {"Authorization": f"Bearer {token}"}
    if hub_administrator_id is None:
        me = await client.get("/auth/me", headers=headers)
        assert me.status_code == 200, me.text
        hub_administrator_id = me.json()["id"]
    response = await client.post(
        "/hubs",
        headers=headers,
        json={"name": name, "description": description, "hub_administrator_id": hub_administrator_id},
    )
    assert response.status_code == 201, response.text
    return response.json()
