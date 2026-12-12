"""The assistant's wiki-wide settings and usage limits as a test needs them, bounds aside."""

from course_work.services.assistant_settings import ASSISTANT
from course_work.services.usage_limits import USAGE_LIMITS


def in_force(monkeypatch, **values) -> None:
    """As though `values` were set and in force, each by its name in `ASSISTANT` or `USAGE_LIMITS`, out of the bounds
    a system administrator keeps to if need be (a wait of a fraction of a second, a quota of 100 tokens): the
    defaults are changed while nothing is set."""
    for name, value in values.items():
        group = ASSISTANT if name in ASSISTANT.defaults else USAGE_LIMITS
        assert name in group.defaults, name
        monkeypatch.setitem(group.defaults, name, value)


async def set_assistant(client, headers: dict[str, str], **values):
    """Set `values` of the assistant's settings as the system administrator of `headers` does, the others as they
    are; the response."""
    in_force_now = (await client.get("/admin/assistant", headers=headers)).json()
    return await client.put("/admin/assistant", json={**in_force_now, **values}, headers=headers)
