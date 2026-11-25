"""Another hub's attachment, asked for directly by its identifier, is refused, and each refusal is a security event
(Table 12 group 6, SR-03, SR-15).

Who asks: a member of another hub, and a member of the attachment's hub just removed, who is still a member of
another hub. Each asks on every route that serves an attachment or its versions: the listing of the page's
attachments, the listing of the attachment's versions, the download and the version download; through the address
of the attachment's own hub, and through the address of their own hub, under the attachment's page and under a page
of their own. Nothing of the attachment is served. Through the attachment's own hub the application refuses, and
records the refusal as it records every refusal of access in a hub: a `hub_access_refused` event. Through their own
hub row-level security finds nothing, and the answer is the 404 of an identifier that does not exist; it is an
`access_refused` event, the same as for an identifier that does not exist, naming what the address asked for in
which hub (SR-04, SR-14). The listing of a page of their own names nothing of the other hub, and is not asked.
"""

from dataclasses import dataclass
from uuid import uuid4

import pytest

from tests.api import WikiClient, add_first_system_administrator, add_user, security_events, signed_in, token_of
from tests.hubs import add_member, create_hub, remove_member

SECRET = b"the safe's code is 4711"


@dataclass
class World:
    client: WikiClient
    # The attachment's hub, its page and the attachment.
    hub: str
    page: str
    attachment: str
    # The asker's own hub and a page in it.
    own_hub: str
    own_page: str
    headers: dict


async def _page(client: WikiClient, hub: str, headers: dict, title: str) -> str:
    created = await client.post(f"/hubs/{hub}/pages", headers=headers, json={"title": title, "content": "Tea."})
    assert created.status_code == 201, created.text
    return created.json()["id"]


async def _world(client: WikiClient, who: str) -> World:
    root = await add_first_system_administrator(client, "root@example.com")
    root_header = await signed_in(client, root)
    root_token = token_of(root_header)
    hub = (await create_hub(client, root_token, "Finance"))["id"]
    own_hub = (await create_hub(client, root_token, "Support"))["id"]
    asker = await add_user(client, "asker@example.com")
    await add_member(client, root_token, own_hub, asker["id"], "admin")
    if who == "a member just removed":
        await add_member(client, root_token, hub, asker["id"], "admin")

    page = await _page(client, hub, root_header, "Safe")
    uploaded = await client.post(
        f"/hubs/{hub}/pages/{page}/attachments", headers=root_header, files={"file": ("safe.txt", SECRET)}
    )
    assert uploaded.status_code == 201, uploaded.text
    world = World(client, hub, page, uploaded.json()["id"], own_hub, "", await signed_in(client, asker))
    world.own_page = await _page(client, own_hub, world.headers, "Mine")
    if who == "a member just removed":
        # What they could do a moment before is what they are refused now.
        served = await client.get(_routes(world, hub, page)["download"], headers=world.headers)
        assert (served.status_code, served.content) == (200, SECRET)
        assert (await remove_member(client, root_token, hub, asker["id"])).status_code == 204
    return world


def _routes(w: World, hub: str, page: str) -> dict[str, str]:
    attachments = f"/hubs/{hub}/pages/{page}/attachments"
    return {
        "listing of the page's attachments": attachments,
        "listing of the attachment's versions": f"{attachments}/{w.attachment}/versions",
        "download": f"{attachments}/{w.attachment}/download",
        "version download": f"{attachments}/{w.attachment}/versions/1/download",
    }


def _addresses(w: World) -> dict[str, tuple[str, str]]:
    """The hub and page each way of asking names, the attachment's identifier being the same."""
    return {
        "through the attachment's own hub": (w.hub, w.page),
        "through their own hub, under the attachment's page": (w.own_hub, w.page),
        "through their own hub, under a page of their own": (w.own_hub, w.own_page),
    }


@pytest.mark.parametrize("who", ["a member of another hub", "a member just removed"])
async def test_another_hubs_attachment_by_its_identifier_is_refused_and_each_refusal_is_a_security_event(
    client: WikiClient, who: str
):
    world = await _world(client, who)

    wrong = []
    for address, (hub, page) in _addresses(world).items():
        for route, path in _routes(world, hub, page).items():
            through_own_hub = hub == world.own_hub
            if through_own_hub and world.page not in path and world.attachment not in path:
                continue
            before = len(await security_events(client, outcome="refused"))
            response = await client.get(path, headers=world.headers)
            refusals = await security_events(client, outcome="refused")
            served = SECRET in response.content or world.attachment in response.text
            if through_own_hub:
                # The same path with every identifier of the other hub replaced by one that does not exist.
                nowhere = path.replace(world.page, str(uuid4())).replace(world.attachment, str(uuid4()))
                missing = await client.get(nowhere, headers=world.headers)
                missing_refusals = await security_events(client, outcome="refused")
                if served or response.status_code != 404:
                    wrong.append(f"{route} {address}: answered {response.status_code} {response.text[:200]}")
                elif (response.status_code, response.content) != (missing.status_code, missing.content):
                    wrong.append(f"{route} {address}: {response.text[:200]}, not as {missing.text[:200]}")
                elif len(refusals) != before + 1 or len(missing_refusals) != before + 2:
                    wrong.append(f"{route} {address}: a 404 not recorded as a refusal")
                elif _as_recorded(refusals[0], path) != _as_recorded(missing_refusals[0], nowhere):
                    wrong.append(f"{route} {address}: recorded as {refusals[0]}, not as {missing_refusals[0]}")
                elif refusals[0]["hub"]["id"] != world.own_hub or refusals[0]["actor"]["email"] != "asker@example.com":
                    wrong.append(f"{route} {address}: recorded as {refusals[0]}")
            elif response.status_code != 403 or served:
                wrong.append(f"{route} {address}: answered {response.status_code} {response.text[:200]}")
            elif len(refusals) != before + 1 or refusals[0]["actor"]["email"] != "asker@example.com":
                wrong.append(f"{route} {address}: refused, but no security event")

    assert not wrong, f"{who}:\n" + "\n".join(wrong)


def _as_recorded(event: dict, path: str) -> dict:
    """An event without its moment, its object named by its place in the address: alike for any identifier there."""
    kept = {key: value for key, value in event.items() if key not in ("occurred_at", "object_id")}
    return kept | {"object_at": path.split("/").index(event["object_id"])}
