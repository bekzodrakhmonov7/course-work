"""The assistant's wiki-wide settings and usage limits set as a system administrator sets them, or, out of the
bounds a system administrator keeps to, put in force as a test needs them."""

from course_work.services.assistant_settings import ASSISTANT
from course_work.services.usage_limits import USAGE_LIMITS


def in_force(monkeypatch, **values) -> None:
    """As though `values` were set and in force, each by its name in `ASSISTANT` or `USAGE_LIMITS`, out of the bounds
    a system administrator keeps to (a wait of a fraction of a second, a prompt of one token): the defaults are changed
    while nothing is set. Within the bounds, set them as an administrator does, with `set_assistant` or
    `set_usage_limits`."""
    for name, value in values.items():
        group = ASSISTANT if name in ASSISTANT.defaults else USAGE_LIMITS
        assert name in group.defaults, name
        monkeypatch.setitem(group.defaults, name, value)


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
