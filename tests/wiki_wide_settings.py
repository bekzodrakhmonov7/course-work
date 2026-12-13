"""Setting a wiki-wide setting over HTTP as a system administrator, for a test that needs a value other than its
default."""

from course_work.models import GlobalRole
from tests.api import WikiClient, _add, signed_in


async def setting_set(client: WikiClient, path: str, **values) -> None:
    """Set `values` of the group at `path` (`/admin/...`), the others kept, as a system administrator stored for it."""
    setter = getattr(client, "settings_setter", None)
    if setter is None:
        setter = client.settings_setter = await _add(client, "settings-setter@example.com", GlobalRole.admin)
    headers = await signed_in(client, setter)
    in_force = (await client.get(path, headers=headers)).json()
    answer = await client.put(path, json=in_force | values, headers=headers)
    assert answer.status_code == 200, answer.text
