from sqlalchemy import select

from course_work.models import AiNoticeAcknowledgment
from tests.api import WikiClient, add_first_system_administrator, add_user, auth_header, login
from tests.chat import add_indexed_page
from tests.hubs import add_member

NOTICE = "/ai-notice"
ACKNOWLEDGE = "/ai-notice/acknowledgments"


async def acknowledge(client: WikiClient, token: str):
    """Press "I understand" on the notice as the caller is shown it now."""
    shown = (await client.get(NOTICE, headers=auth_header(token))).json()
    return await client.post(
        ACKNOWLEDGE, json={"version": shown["version"], "kept_days": shown["kept_days"]}, headers=auth_header(token)
    )


async def acknowledgments(client: WikiClient) -> list[AiNoticeAcknowledgment]:
    async with client.sessions() as db:
        return list(await db.scalars(select(AiNoticeAcknowledgment).order_by(AiNoticeAcknowledgment.acknowledged_at)))


async def viewer_in_a_hub(client: WikiClient, *, acknowledged: bool) -> tuple[str, str, dict, str]:
    """A hub with a page, and a viewer of it who acknowledged the notice when added or never did: the hub, the root's
    token, the viewer and their token."""
    await add_first_system_administrator(client, "root@example.com")
    root = await login(client, "root@example.com")
    hub_id, _ = await add_indexed_page(client, root, "Handbook", "handbook text")
    viewer = await add_user(client, "viewer@example.com", acknowledged=acknowledged)
    await add_member(client, root, hub_id, viewer["id"], "viewer")
    return hub_id, root, viewer, await login(client, "viewer@example.com")
