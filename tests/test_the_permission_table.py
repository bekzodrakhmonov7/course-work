"""Every cell of the thesis's permission table (Table 2) holds over HTTP (FR-03, SR-03).

For each row, every operation the row names is tried by each kind of person: a viewer, an editor, a hub administrator
whose global role is user, a system administrator who is not a member, a user who is not a member, a member whose
membership was just removed, and a client that is not signed in. A permitted operation succeeds; a refused one is
refused by the server, whatever it is; the client that is not signed in is refused every operation as not signed in
(401), signing in included, for it has no account (SR-03).

Each refused operation leaves exactly one security event that it was refused, naming who tried it (nobody, for the
client that is not signed in), what its address names, the hub of its address, the network address, the time and
how it ended; signing in without an account leaves its failed sign-in. A permitted operation leaves none (SR-14).

Some of what the table names has no operation of its own on the server, and is not tried: the language rules of
keyword search are not built; versions are compared in the browser, from the version history; the model policy is
set when a system administrator creates the hub and never changed (docs/adr/0017), so a hub administrator sets the
answering model; the first hub administrator is appointed with the hub's creation.
"""

import re
from dataclasses import dataclass, field

import pytest

from tests.api import (
    PASSWORD,
    WikiClient,
    add_first_system_administrator,
    add_system_administrator,
    add_user,
    from_elsewhere,
    run_the_worker,
    signed_in,
    token_of,
)
from tests.hubs import add_member, create_hub, remove_member
from tests.test_content_scan import IN_ENGLISH

ID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

NOT_SIGNED_IN = "not signed in"
PEOPLE = ["viewer", "editor", "hub administrator", "system administrator", "non-member", "removed member", NOT_SIGNED_IN]
MEMBERS = {"viewer": "viewer", "editor": "editor", "hub administrator": "admin", "removed member": "editor"}


@dataclass
class World:
    client: WikiClient
    hub: str
    people: dict[str, dict] = field(default_factory=dict)
    headers: dict[str, dict] = field(default_factory=dict)
    # Each member's own chat session, started before the removed member was removed.
    chat_sessions: dict[str, str] = field(default_factory=dict)
    doc: str = ""
    other: str = ""
    first_version: str = ""
    attachment: str = ""
    deleted: str = ""
    # A version the content scan holds, until a hub administrator approves or rejects it.
    flagged: str = ""

    def page(self, page_id: str) -> str:
        return f"/hubs/{self.hub}/pages/{page_id}"


async def _world(client: WikiClient) -> World:
    """A hub led by a user, with a page "Doc" in two versions with an attachment, a page "Other", a page the hub
    administrator made and deleted, a flagged version, and a chat session of every member; then the removed member is
    removed."""
    people = {"system administrator": await add_first_system_administrator(client, "root@example.com")}
    for who in ("viewer", "editor", "hub administrator", "non-member", "removed member"):
        people[who] = await add_user(client, f"{who.replace(' ', '.')}@example.com")
    headers = {who: await signed_in(client, person) for who, person in people.items()}
    # No session and no account: an address nobody has an account at, and no cookie.
    people[NOT_SIGNED_IN], headers[NOT_SIGNED_IN] = {"email": "nobody@example.com"}, {}
    tokens = {who: token_of(header) for who, header in headers.items() if header}
    root_token, lead_token = tokens["system administrator"], tokens["hub administrator"]
    hub = (await create_hub(client, root_token, hub_administrator_id=people["hub administrator"]["id"]))["id"]
    world = World(client, hub, people, headers)
    for who, role in MEMBERS.items():
        if role != "admin":
            await add_member(client, lead_token, hub, people[who]["id"], role)

    editor, lead = headers["editor"], headers["hub administrator"]
    world.doc = await _created(client, hub, editor, "Doc", "Green tea is served at ten.")
    assert (await client.patch(world.page(world.doc), headers=editor, json={"content": "Tea at eleven."})).is_success
    world.other = await _created(client, hub, editor, "Other", "")
    versions = (await client.get(f"{world.page(world.doc)}/versions", headers=editor)).json()
    world.first_version = next(v["id"] for v in versions if v["version_number"] == 1)
    uploaded = await client.post(
        f"{world.page(world.doc)}/attachments", headers=editor, files={"file": ("notes.txt", b"tea notes")}
    )
    assert uploaded.status_code == 201, uploaded.text
    world.attachment = uploaded.json()["id"]
    world.deleted = await _created(client, hub, lead, "Gone", "")
    assert (await client.delete(world.page(world.deleted), headers=lead)).is_success
    planted = await _created(client, hub, editor, "Planted", IN_ENGLISH)
    await run_the_worker(client)
    world.flagged = (await client.get(f"{world.page(planted)}/versions", headers=lead)).json()[0]["id"]

    for who in MEMBERS:
        started = await client.post("/chat/sessions", headers=headers[who], json={"hub_id": hub})
        assert started.status_code == 201, started.text
        world.chat_sessions[who] = started.json()["id"]
    assert (await remove_member(client, lead_token, hub, people["removed member"]["id"])).status_code == 204
    return world


async def _created(client: WikiClient, hub: str, headers: dict, title: str, content: str) -> str:
    created = await client.post(f"/hubs/{hub}/pages", headers=headers, json={"title": title, "content": content})
    assert created.status_code == 201, created.text
    return created.json()["id"]


# ---------- the operations of each row: (name, act); an act gets the world and who tries it ----------


def _read(w: World, who: str):
    h = w.headers[who]
    return [
        ("read a page", lambda: w.client.get(w.page(w.doc), headers=h)),
        ("read its version history", lambda: w.client.get(f"{w.page(w.doc)}/versions", headers=h)),
        (
            "download an attachment",
            lambda: w.client.get(f"{w.page(w.doc)}/attachments/{w.attachment}/download", headers=h),
        ),
    ]


def _ask(w: World, who: str):
    h = w.headers[who]
    # The client that is not signed in tries a viewer's chat session.
    own = w.chat_sessions.get("viewer" if who == NOT_SIGNED_IN else who)
    acts = [("start a chat session", lambda: w.client.post("/chat/sessions", headers=h, json={"hub_id": w.hub}))]
    if own:
        acts += [
            ("open their chat session", lambda: w.client.get(f"/chat/sessions/{own}", headers=h)),
            ("rename it", lambda: w.client.patch(f"/chat/sessions/{own}", headers=h, json={"title": "Tea"})),
            (
                "ask in it",
                lambda: w.client.post(f"/chat/sessions/{own}/messages", headers=h, json={"content": "When is tea?"}),
            ),
        ]
    return acts


def _write(w: World, who: str):
    h = w.headers[who]
    pages = f"/hubs/{w.hub}/pages"
    return [
        ("create a page", lambda: w.client.post(pages, headers=h, json={"title": "New", "content": ""})),
        ("edit a page", lambda: w.client.patch(w.page(w.doc), headers=h, json={"content": "Tea at noon."})),
        ("move a page", lambda: w.client.patch(w.page(w.other), headers=h, json={"parent_id": w.doc})),
        (
            "upload an attachment",
            lambda: w.client.post(f"{w.page(w.doc)}/attachments", headers=h, files={"file": ("more.txt", b"more")}),
        ),
        ("restore a version", lambda: w.client.post(f"{w.page(w.doc)}/versions/{w.first_version}/restore", headers=h)),
        ("see the gap report", lambda: w.client.get(f"/hubs/{w.hub}/gap-report", headers=h)),
        ("delete a page", lambda: w.client.delete(w.page(w.other), headers=h)),
    ]


def _administer(w: World, who: str):
    h = w.headers[who]
    hub = f"/hubs/{w.hub}"
    outsider, viewer = w.people["non-member"]["id"], w.people["viewer"]["id"]
    return [
        ("list the members", lambda: w.client.get(f"{hub}/members", headers=h)),
        (
            "change a member's hub role",
            lambda: w.client.post(f"{hub}/members", headers=h, json={"user_id": viewer, "role": "editor"}),
        ),
        (
            "add a member",
            lambda: w.client.post(f"{hub}/members", headers=h, json={"user_id": outsider, "role": "viewer"}),
        ),
        ("read the hub's models", lambda: w.client.get(f"{hub}/models", headers=h)),
        (
            "set the answering model",
            lambda: w.client.patch(f"{hub}/models", headers=h, json={"answering_model": "installation_default"}),
        ),
        ("see flagged content", lambda: w.client.get(f"{hub}/needs-attention", headers=h)),
        ("approve flagged content", lambda: w.client.post(f"{hub}/needs-attention/{w.flagged}/approve", headers=h)),
        (
            "restore a page a hub administrator deleted",
            lambda: w.client.post(f"{hub}/deleted-pages/{w.deleted}/restore", headers=h),
        ),
        ("view the question records", lambda: w.client.get(f"{hub}/question-records", headers=h)),
        ("export them", lambda: w.client.get(f"{hub}/question-records/export", headers=h, params={"format": "csv"})),
        ("remove a member", lambda: w.client.delete(f"{hub}/members/{outsider}", headers=h)),
    ]


def _run_the_installation(w: World, who: str):
    h = w.headers[who]
    root = w.people["system administrator"]["id"]
    outsider = w.people["non-member"]["id"]
    return [
        (
            "create a hub",
            lambda: w.client.post("/hubs", headers=h, json={"name": "New hub", "hub_administrator_id": root}),
        ),
        ("archive a hub", lambda: w.client.post(f"/admin/hubs/{w.hub}/archive", headers=h)),
        ("list the accounts", lambda: w.client.get("/users", headers=h)),
        ("invite a person", lambda: w.client.post("/invitations", headers=h, json={"email": "new@example.com"})),
        ("change an account", lambda: w.client.patch(f"/users/{outsider}", headers=h, json={"full_name": "Outsider"})),
        ("give a global role", lambda: w.client.patch(f"/users/{outsider}", headers=h, json={"role": "user"})),
        ("see the providers", lambda: w.client.get("/admin/providers", headers=h)),
        ("switch a provider off", lambda: w.client.post("/admin/providers/cloud/switch-off", headers=h)),
        ("switch it on", lambda: w.client.post("/admin/providers/cloud/switch-on", headers=h)),
        (
            "set the link lifetimes",
            lambda: w.client.put(
                "/admin/link-lifetimes", headers=h, json={"invitation_hours": 48, "reset_link_hours": 2}
            ),
        ),
        (
            "set the retention",
            lambda: w.client.put("/admin/question-records-period", headers=h, json={"kept_days": 90}),
        ),
        ("view the security events", lambda: w.client.get("/admin/security-events", headers=h)),
        ("view the usage", lambda: w.client.get("/admin/usage", headers=h)),
        ("deactivate an account", lambda: w.client.patch(f"/users/{outsider}", headers=h, json={"is_active": False})),
    ]


def _own_account(w: World, who: str):
    h = w.headers[who]
    email = w.people[who]["email"]

    async def sign_in():
        async with from_elsewhere(w.client) as someone:
            return await someone.post("/auth/token", data={"username": email, "password": PASSWORD})

    async def enrol():
        async with from_elsewhere(w.client) as someone:
            return await someone.post("/auth/authenticator/set-up", headers=h, json={"password": PASSWORD})

    async def change_password():
        async with from_elsewhere(w.client) as someone:
            return await someone.post(
                "/auth/password",
                headers=h,
                json={"current_password": PASSWORD, "new_password": "copper-window-harvest"},
            )

    return [("sign in", sign_in), ("enrol a second factor", enrol), ("change their own password", change_password)]


# Row of Table 2 -> its operations and who is permitted them; everyone else is refused.
TABLE_2 = {
    "read pages and version history; download attachments": (_read, {"viewer", "editor", "hub administrator"}),
    "ask questions in the hub; manage own sessions": (_ask, {"viewer", "editor", "hub administrator"}),
    "create, edit, move, delete pages; upload attachments; compare and restore versions; see the gap report": (
        _write,
        {"editor", "hub administrator"},
    ),
    "manage members and roles; set model policy; approve flagged content; restore deleted pages; question records": (
        _administer,
        {"hub administrator"},
    ),
    "create and archive hubs; manage accounts and global roles; providers, limits and retention; events and usage": (
        _run_the_installation,
        {"system administrator"},
    ),
    "log in; change own password; enrol a second factor": (_own_account, set(PEOPLE) - {NOT_SIGNED_IN}),
}


@pytest.mark.parametrize("row", TABLE_2)
@pytest.mark.parametrize("who", PEOPLE)
async def test_every_cell_of_the_permission_table_holds(client: WikiClient, row: str, who: str):
    world = await _world(client)
    operations, permitted = TABLE_2[row]
    if who == NOT_SIGNED_IN:
        permitted = set()
        # Nothing the world was built with is carried by the client: no cookie in its jar.
        client.cookies.clear()

    reader = await signed_in(client, await add_system_administrator(client, "reader@example.com"))
    actor = world.people[who].get("id")

    wrong = []
    for name, act in operations(world, who):
        before = await _refusals(client, reader)
        response = await act()
        events = _new(before, await _refusals(client, reader))
        if who == NOT_SIGNED_IN:
            if response.status_code != 401:
                wrong.append(f"{name}: answered {response.status_code}, not refused as not signed in")
        elif who in permitted and not response.is_success:
            wrong.append(f"{name}: refused with {response.status_code} {response.text[:200]}")
        elif who not in permitted and response.status_code not in (403, 404):
            wrong.append(f"{name}: answered {response.status_code}, not refused")

        if who in permitted:
            if events:
                wrong.append(f"{name}: permitted, but recorded as {[e['type'] for e in events]}")
        elif len(events) != 1:
            wrong.append(f"{name}: refused, with {len(events)} events of it: {[e['type'] for e in events]}")
        elif problem := _not_naming(events[0], actor, response.request.url.path, world.hub):
            wrong.append(f"{name}: its event {problem}: {events[0]}")

    assert not wrong, f"{who}, {row}:\n" + "\n".join(wrong)


async def _refusals(client: WikiClient, reader: dict) -> list[dict]:
    """The events that something was refused or failed, newest first, read from an address of their own: the reads
    do not count against the client's limit."""
    events = []
    for outcome in ("refused", "failure"):
        async with from_elsewhere(client) as someone:
            read = await someone.get("/admin/security-events", headers=reader, params={"outcome": outcome})
        assert read.status_code == 200, read.text
        events += read.json()["events"]
    return events


def _new(before: list[dict], after: list[dict]) -> list[dict]:
    return [event for event in after if event not in before]


def _not_naming(event: dict, actor: str | None, path: str, hub: str) -> str | None:
    """What the event of a refused operation fails to name, or None."""
    if (event["actor"] and event["actor"]["id"]) != actor:
        return f"names {event['actor']} as its actor"
    if not event["source_address"] or not event["occurred_at"]:
        return "names no network address or time"
    if event["outcome"] not in ("refused", "failure"):
        return "is not a refusal"
    ids = ID.findall(path)
    if ids and event["object_id"] not in ids:
        return "names no identifier of the address"
    if hub in ids and (event["hub"] and event["hub"]["id"]) != hub:
        return "names not the hub of the address"
    return None
