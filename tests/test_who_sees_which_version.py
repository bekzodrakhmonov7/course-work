"""Viewers read the current version of a page, editors and hub administrators the newest (docs/adr/0005).

Pages are saved and read over HTTP; the worker is the wiki's second process,
which the test steps itself (`run_the_worker`).
"""

from tests.api import WikiClient, add_first_system_administrator, add_user, auth_header, login, run_the_worker
from tests.hubs import add_member, create_hub
from tests.test_chat import start_session
from tests.test_current_version import Hub


class Members(Hub):
    """A hub of the first system administrator, its hub administrator, with an editor and a viewer."""

    editor: dict[str, str]
    viewer: dict[str, str]

    async def read(self, page_id: str, headers: dict[str, str]) -> dict:
        read = await self.client.get(f"/hubs/{self.id}/pages/{page_id}", headers=headers)
        assert read.status_code == 200, read.text
        return read.json()

    async def edit(self, page_id: str, **changes) -> dict:
        saved = await self.client.patch(f"/hubs/{self.id}/pages/{page_id}", headers=self.editor, json=changes)
        assert saved.status_code == 200, saved.text
        return saved.json()


async def _members(client: WikiClient) -> Members:
    await add_first_system_administrator(client, "admin@example.com")
    token = await login(client, "admin@example.com")
    hub_id = (await create_hub(client, token, "Tea"))["id"]
    hub = Members(client, token, hub_id, await start_session(client, token, hub_id))
    for role in ("editor", "viewer"):
        user = await add_user(client, f"{role}@example.com")
        await add_member(client, token, hub_id, user["id"], role)
        setattr(hub, role, auth_header(await login(client, f"{role}@example.com")))
    return hub


# ---------- a save ----------


async def test_after_a_save_a_viewer_reads_the_old_text_until_it_is_current_and_an_editor_the_new_text_at_once(client):
    hub = await _members(client)
    page_id = await hub.create("<p>oolong</p>")
    await run_the_worker(client)

    await hub.edit(page_id, content="<p>sencha</p>")

    assert (await hub.read(page_id, hub.viewer))["content"] == "<p>oolong</p>"
    assert (await hub.read(page_id, hub.editor))["content"] == "<p>sencha</p>"
    assert (await hub.read(page_id, hub.headers))["content"] == "<p>sencha</p>"
    await run_the_worker(client)
    assert (await hub.read(page_id, hub.viewer))["content"] == "<p>sencha</p>"


async def test_what_a_viewer_reads_and_what_a_question_is_answered_from_are_the_same_version_at_every_step(client):
    hub = await _members(client)

    async def as_the_viewer_reads_it(page_id: str) -> list[str]:
        read = await client.get(f"/hubs/{hub.id}/pages/{page_id}", headers=hub.viewer)
        return [] if read.status_code == 404 else [read.json()["content"]]

    page_id = await hub.create("oolong")
    assert await as_the_viewer_reads_it(page_id) == await hub.answered_from() == []
    await run_the_worker(client)
    assert await as_the_viewer_reads_it(page_id) == await hub.answered_from() == ["oolong"]
    await hub.edit(page_id, content="sencha")
    assert await as_the_viewer_reads_it(page_id) == await hub.answered_from() == ["oolong"]
    await run_the_worker(client)
    assert await as_the_viewer_reads_it(page_id) == await hub.answered_from() == ["sencha"]


async def test_an_editor_is_served_the_newest_version_with_the_number_of_the_one_answers_come_from(client):
    hub = await _members(client)
    page_id = await hub.create("<p>oolong</p>")
    await run_the_worker(client)

    await hub.edit(page_id, content="<p>sencha</p>")

    for headers in (hub.editor, hub.headers):
        served = await hub.read(page_id, headers)
        assert (served["content"], served["latest_version_number"], served["current_version_number"]) == (
            "<p>sencha</p>",
            2,
            1,
        )
    viewer = await hub.read(page_id, hub.viewer)
    assert (viewer["latest_version_number"], viewer["current_version_number"]) == (1, 1)


async def test_a_viewer_cannot_tell_from_a_page_that_a_newer_version_waits(client):
    hub = await _members(client)
    first = await hub.create("<p>oolong</p>")
    second = await hub.create("<p>assam</p>")
    attachments_url = f"/hubs/{hub.id}/pages/{first}/attachments"
    for data in (b"%PDF-1.4\n|oolong", b"%PDF-1.4\n|sencha"):
        uploaded = await client.post(attachments_url, headers=hub.headers, files={"file": ("report.pdf", data)})
        assert uploaded.status_code == 201, uploaded.text
        await run_the_worker(client)

    async def as_the_viewer_is_served_it() -> tuple:
        read = await hub.read(first, hub.viewer)
        listed = (await client.get(f"/hubs/{hub.id}/pages", headers=hub.viewer)).json()
        return (
            read["updated_at"],
            read["updated_by"],
            [a["version_count"] for a in read["attachments"]],
            [(p["id"], p["updated_at"], p["updated_by_id"]) for p in listed],
        )

    before = await as_the_viewer_is_served_it()
    # The editor saves the page and uploads a third version of its file; neither is current yet.
    await hub.edit(first, content="<p>sencha</p>")
    uploaded = await client.post(attachments_url, headers=hub.editor, files={"file": ("report.pdf", b"%PDF-1.4|x")})
    assert uploaded.status_code == 201, uploaded.text

    assert await as_the_viewer_is_served_it() == before
    assert [p for p, _, _ in before[3]] == [second, first]
    await run_the_worker(client)
    updated_at, updated_by, version_counts, listed = await as_the_viewer_is_served_it()
    assert (updated_by["email"], version_counts) == ("editor@example.com", [3])
    assert [p for p, _, _ in listed] == [first, second]
    assert updated_at > before[0]


async def test_an_editor_who_saves_twice_before_indexing_edits_from_their_first_save(client):
    hub = await _members(client)
    page_id = await hub.create("<p>oolong</p>")
    await run_the_worker(client)

    await hub.edit(page_id, content="<p>sencha</p>")
    opened = await hub.read(page_id, hub.editor)
    await hub.edit(page_id, content=opened["content"] + "<p>matcha</p>")
    await run_the_worker(client)

    assert (await hub.read(page_id, hub.viewer))["content"] == "<p>sencha</p><p>matcha</p>"


# ---------- a page with no current version ----------


async def test_a_new_page_is_not_found_by_a_viewer_and_absent_from_their_page_tree_until_it_is_current(client):
    hub = await _members(client)
    page_id = await hub.create("oolong", title="Oolong")

    async def listed(headers: dict[str, str]) -> list[str]:
        response = await client.get(f"/hubs/{hub.id}/pages", headers=headers)
        assert response.status_code == 200, response.text
        return sorted(page["title"] for page in response.json())

    assert (await client.get(f"/hubs/{hub.id}/pages/{page_id}", headers=hub.viewer)).status_code == 404
    assert (await client.get(f"/hubs/{hub.id}/pages/{page_id}/versions", headers=hub.viewer)).status_code == 404
    assert await listed(hub.viewer) == []
    assert await listed(hub.editor) == ["Oolong"]
    await run_the_worker(client)
    assert await listed(hub.viewer) == ["Oolong"]
    assert (await hub.read(page_id, hub.viewer))["content"] == "oolong"


async def test_a_current_child_page_under_a_page_with_no_current_version_is_a_top_level_page_for_a_viewer(client):
    hub = await _members(client)
    child_id = await hub.create("sencha", title="Sencha")
    await run_the_worker(client)
    parent_id = await hub.create("green teas", title="Green teas")
    await hub.save(child_id, parent_id=parent_id)

    async def place(headers: dict[str, str]) -> tuple[str | None, dict[str, str | None]]:
        listed = await client.get(f"/hubs/{hub.id}/pages", headers=headers)
        assert listed.status_code == 200, listed.text
        return (await hub.read(child_id, headers))["parent_id"], {p["title"]: p["parent_id"] for p in listed.json()}

    assert await place(hub.viewer) == (None, {"Sencha": None})
    assert await place(hub.editor) == (parent_id, {"Sencha": parent_id, "Green teas": None})
    await run_the_worker(client)
    assert await place(hub.viewer) == (parent_id, {"Sencha": parent_id, "Green teas": None})


# ---------- history ----------


async def test_a_viewer_lists_only_versions_that_have_been_current_and_never_a_skipped_one(client):
    hub = await _members(client)
    page_id = await hub.create("oolong")
    await run_the_worker(client)

    async def history(headers: dict[str, str]) -> list[tuple[int, bool, str]]:
        listed = await client.get(f"/hubs/{hub.id}/pages/{page_id}/versions", headers=headers)
        assert listed.status_code == 200, listed.text
        return [(v["version_number"], v["is_latest"], v["content"]) for v in listed.json()]

    await hub.edit(page_id, content="sencha")
    await hub.edit(page_id, content="matcha")
    assert await history(hub.viewer) == [(1, True, "oolong")]
    await run_the_worker(client)

    assert await history(hub.viewer) == [(3, True, "matcha"), (1, False, "oolong")]
    assert await history(hub.editor) == [(3, True, "matcha"), (2, False, "sencha"), (1, False, "oolong")]
