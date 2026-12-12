"""The assistant's wiki-wide settings and usage limits set as a system administrator sets them."""


async def set_assistant(client, headers: dict[str, str], **values):
    """Set `values` of the assistant's settings as the system administrator of `headers` does, the others as they
    are; the response."""
    in_force_now = (await client.get("/admin/assistant", headers=headers)).json()
    return await client.put("/admin/assistant", json={**in_force_now, **values}, headers=headers)


async def set_usage_limits(client, headers: dict[str, str], **values):
    """Set `values` of the usage limits as the system administrator of `headers` does, the others as they are; the
    response."""
    in_force_now = (await client.get("/admin/usage-limits", headers=headers)).json()
    return await client.put("/admin/usage-limits", json={**in_force_now, **values}, headers=headers)
