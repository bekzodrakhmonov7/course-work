"""A deleted page leaves view and a hub administrator restores it.

Deleting a page makes it and every page under it that is not already deleted point at one new
deletion; nothing is erased. A deleted page answers as an unknown page does, until a hub
administrator restores it, which is possible for 30 days by the server's clock. After that it
is erased for good, in passing, by the next deletion or list of deleted pages in the wiki. What
an editor restores is in `test_an_editor_restores_a_deleted_page`.
"""

import uuid
from datetime import datetime, timedelta
from unittest.mock import patch

from httpx import AsyncClient, Response
from sqlalchemy import func, select

from course_work.models import Attachment, Page, PageChunk, PageVersion
from tests.api import WikiClient, add_first_system_administrator, add_user, auth_header, login, run_the_worker
from tests.hubs import add_member, create_hub
from tests.test_chat import sse_events, start_session

RESTORABLE_FOR = timedelta(days=30)


async def _hub(client: AsyncClient) -> dict:
    """A hub whose hub administrator is "admin", with the editors Ann and Boris, the viewer Vic and the outsider Otto."""
    await add_first_system_administrator(client, "admin@example.com")
    admin = await login(client, "admin@example.com")
    hub_id = (await create_hub(client, admin, "Handbook"))["id"]
    tokens, ids = {"admin": admin}, {}
    for name, role in [("ann", "editor"), ("boris", "editor"), ("vic", "viewer"), ("otto", None)]:
        user = await add_user(client, f"{name}@example.com", full_name=name.capitalize())
        if role:
            await add_member(client, admin, hub_id, user["id"], role)
        tokens[name] = await login(client, f"{name}@example.com")
        ids[name] = user["id"]
    return {"hub_id": hub_id, "tokens": tokens, "ids": ids}


async def _create(client: AsyncClient, token: str, hub_id: str, title: str, parent_id: str | None = None, content: str = "") -> str:
    resp = await client.post(
        f"/hubs/{hub_id}/pages",
        headers=auth_header(token),
        json={"title": title, "parent_id": parent_id, "content": content},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


async def _attach(
    client: AsyncClient, token: str, hub_id: str, page_id: str, filename: str = "notes.txt", data: bytes = b"some notes"
) -> str:
    """Upload the file and have the worker make it current; a name the page already has becomes the
    attachment's next version."""
    resp = await client.post(
        f"/hubs/{hub_id}/pages/{page_id}/attachments",
        headers=auth_header(token),
        files={"file": (filename, data, "text/plain")},
    )
    assert resp.status_code == 201, resp.text
    await run_the_worker(client)
    return resp.json()["id"]


async def _delete(client: AsyncClient, token: str, hub_id: str, page_id: str) -> None:
    resp = await client.delete(f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token))
    assert resp.status_code == 204, resp.text


async def _deleted_pages(client: AsyncClient, token: str, hub_id: str) -> Response:
    return await client.get(f"/hubs/{hub_id}/deleted-pages", headers=auth_header(token))


async def _restore(client: AsyncClient, token: str, hub_id: str, page_id: str) -> Response:
    return await client.post(f"/hubs/{hub_id}/deleted-pages/{page_id}/restore", headers=auth_header(token))


async def _titles(client: AsyncClient, token: str, hub_id: str) -> set[str]:
    resp = await client.get(f"/hubs/{hub_id}/pages", headers=auth_header(token))
    assert resp.status_code == 200, resp.text
    return {page["title"] for page in resp.json()}


async def test_a_deleted_page_and_the_pages_under_it_answer_not_found_on_every_route_but_are_still_stored(
    client: WikiClient,
):
    ctx = await _hub(client)
    hub_id, admin, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    top = await _create(client, admin, hub_id, "Top")
    child = await _create(client, ann, hub_id, "Child", parent_id=top)
    await _create(client, ann, hub_id, "Kept")
    attachment = await _attach(client, ann, hub_id, child)
    await _attach(client, ann, hub_id, child, data=b"newer notes")
    stored_bytes = client.storage.paths
    # Current, so that the viewer is served them too until they are deleted.
    await run_the_worker(client)

    await _delete(client, admin, hub_id, top)

    for token in (admin, ann, ctx["tokens"]["vic"]):
        headers = auth_header(token)
        assert await _titles(client, token, hub_id) == {"Kept"}
        for page_id in (top, child):
            page_url = f"/hubs/{hub_id}/pages/{page_id}"
            answers = {
                "read": await client.get(page_url, headers=headers),
                "versions": await client.get(f"{page_url}/versions", headers=headers),
                "attachments": await client.get(f"{page_url}/attachments", headers=headers),
                "download": await client.get(f"{page_url}/attachments/{attachment}/download", headers=headers),
                "attachment versions": await client.get(f"{page_url}/attachments/{attachment}/versions", headers=headers),
                "version download": await client.get(
                    f"{page_url}/attachments/{attachment}/versions/1/download", headers=headers
                ),
            }
            assert {what: resp.status_code for what, resp in answers.items()} == dict.fromkeys(answers, 404)
            assert answers["read"].json()["detail"] == "Page not found"
    assert client.storage.paths == stored_bytes


async def _ask(client: AsyncClient, token: str, session_id: str, question: str) -> list[str]:
    """Ask in the chat session with no language model; the texts of the sources the answer cites."""
    with patch("course_work.services.rag.ai_retrieval.get_llm", return_value=None):
        resp = await client.post(
            f"/chat/sessions/{session_id}/messages",
            headers={**auth_header(token), "Accept": "text/event-stream"},
            json={"content": question},
        )
    assert resp.status_code == 200, resp.text
    (sources,) = [event["sources"] for event in sse_events(resp.text) if event["type"] == "sources"]
    return [source["content"] for source in sources]


async def test_a_question_the_page_answered_finds_nothing_while_it_is_deleted_and_again_after_restoring(
    client: WikiClient,
):
    ctx = await _hub(client)
    hub_id, admin, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    top = await _create(client, ann, hub_id, "Tea", content="tea ceremony")
    await _create(client, ann, hub_id, "Leaves", parent_id=top, content="green leaves")
    await run_the_worker(client)
    session_id = await start_session(client, ann, hub_id)
    assert await _ask(client, ann, session_id, "tea ceremony") == ["tea ceremony", "green leaves"]
    before = (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(ann))).json()["messages"]

    await _delete(client, admin, hub_id, top)

    assert await _ask(client, ann, session_id, "tea ceremony") == []
    # The old answer, and the sources it cited, are as they were.
    after = (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(ann))).json()["messages"]
    assert after[: len(before)] == before

    assert (await _restore(client, admin, hub_id, top)).status_code == 200
    # Without indexing: restoring writes no work.
    assert await client.worker.step() is None
    assert await _ask(client, ann, session_id, "tea ceremony") == ["tea ceremony", "green leaves"]


async def test_a_hub_administrator_lists_the_deletion_with_its_facts(client: WikiClient):
    ctx = await _hub(client)
    hub_id, admin, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    top = await _create(client, ann, hub_id, "Top")
    child = await _create(client, ann, hub_id, "Child", parent_id=top)
    await _create(client, ann, hub_id, "Grandchild", parent_id=child)
    deleted_at = client.clock()

    await _delete(client, ann, hub_id, top)

    resp = await _deleted_pages(client, admin, hub_id)
    assert resp.status_code == 200, resp.text
    (entry,) = resp.json()
    assert (entry["id"], entry["title"], entry["pages_under"], entry["parent_is_deleted"]) == (top, "Top", 2, False)
    assert (entry["deleted_by"]["full_name"], entry["deleted_by"]["email"]) == ("Ann", "ann@example.com")
    assert entry["deleted_at"] == _as_json(deleted_at)
    assert entry["restorable_until"] == _as_json(deleted_at + RESTORABLE_FOR)


async def test_a_viewer_and_a_non_member_are_refused_the_list(client: WikiClient):
    ctx = await _hub(client)
    hub_id, tokens = ctx["hub_id"], ctx["tokens"]
    await _delete(client, tokens["ann"], hub_id, await _create(client, tokens["ann"], hub_id, "Ann's"))

    for name in ("vic", "otto"):
        assert (await _deleted_pages(client, tokens[name], hub_id)).status_code == 403, name


async def test_restoring_brings_back_the_page_with_the_pages_under_it_their_versions_and_attachments(
    client: WikiClient,
):
    ctx = await _hub(client)
    hub_id, admin, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    parent = await _create(client, ann, hub_id, "Parent")
    top = await _create(client, ann, hub_id, "Top", parent_id=parent, content="first")
    resp = await client.patch(f"/hubs/{hub_id}/pages/{top}", headers=auth_header(ann), json={"content": "second"})
    assert resp.status_code == 200, resp.text
    child = await _create(client, ann, hub_id, "Child", parent_id=top)
    attachment = await _attach(client, ann, hub_id, child)
    await _attach(client, ann, hub_id, child, data=b"newer notes")
    await _delete(client, admin, hub_id, top)

    restored = await _restore(client, admin, hub_id, top)

    assert restored.status_code == 200, restored.text
    assert (restored.json()["id"], restored.json()["parent_id"], restored.json()["content"]) == (top, parent, "second")
    assert await _titles(client, ann, hub_id) == {"Parent", "Top", "Child"}
    headers = auth_header(ann)
    versions = (await client.get(f"/hubs/{hub_id}/pages/{top}/versions", headers=headers)).json()
    assert [v["content"] for v in versions] == ["second", "first"]
    assert (await client.get(f"/hubs/{hub_id}/pages/{child}", headers=headers)).json()["parent_id"] == top
    attachment_url = f"/hubs/{hub_id}/pages/{child}/attachments/{attachment}"
    download = await client.get(f"{attachment_url}/download", headers=headers)
    assert (download.status_code, download.content) == (200, b"newer notes")
    listed = (await client.get(f"{attachment_url}/versions", headers=headers)).json()
    assert [(v["version_number"], v["is_current"]) for v in listed] == [(2, True), (1, False)]
    first = await client.get(f"{attachment_url}/versions/1/download", headers=headers)
    assert (first.status_code, first.content) == (200, b"some notes")
    assert (await _deleted_pages(client, admin, hub_id)).json() == []


async def test_a_child_page_deleted_earlier_stays_deleted_when_its_parent_is_restored_and_comes_back_under_it_later(
    client: WikiClient,
):
    ctx = await _hub(client)
    hub_id, admin, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    parent = await _create(client, ann, hub_id, "Parent")
    child = await _create(client, ann, hub_id, "Child", parent_id=parent)
    await _delete(client, ann, hub_id, child)
    client.clock.pass_(minutes=1)
    await _delete(client, ann, hub_id, parent)
    listed = (await _deleted_pages(client, admin, hub_id)).json()
    assert [(e["title"], e["parent_is_deleted"]) for e in listed] == [("Parent", False), ("Child", True)]

    assert (await _restore(client, admin, hub_id, parent)).status_code == 200

    assert await _titles(client, ann, hub_id) == {"Parent"}
    (entry,) = (await _deleted_pages(client, admin, hub_id)).json()
    assert (entry["title"], entry["parent_is_deleted"]) == ("Child", False)
    restored = await _restore(client, admin, hub_id, child)
    assert restored.json()["parent_id"] == parent


async def test_a_page_restored_while_its_parent_is_still_deleted_stands_at_the_top_of_the_hub(client: WikiClient):
    ctx = await _hub(client)
    hub_id, admin, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    parent = await _create(client, ann, hub_id, "Parent")
    child = await _create(client, ann, hub_id, "Child", parent_id=parent)
    grandchild = await _create(client, ann, hub_id, "Grandchild", parent_id=child)
    await _delete(client, ann, hub_id, child)
    await _delete(client, ann, hub_id, parent)

    restored = await _restore(client, admin, hub_id, child)

    assert (restored.status_code, restored.json()["parent_id"]) == (200, None)
    assert await _titles(client, ann, hub_id) == {"Child", "Grandchild"}
    grandchild_now = await client.get(f"/hubs/{hub_id}/pages/{grandchild}", headers=auth_header(ann))
    assert grandchild_now.json()["parent_id"] == child
    # Restoring the parent later leaves the child where it now stands.
    assert (await _restore(client, admin, hub_id, parent)).status_code == 200
    assert (await client.get(f"/hubs/{hub_id}/pages/{child}", headers=auth_header(ann))).json()["parent_id"] is None


async def test_a_hub_administrator_restores_a_single_page_from_inside_a_deletion(client: WikiClient):
    ctx = await _hub(client)
    hub_id, admin, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    top = await _create(client, ann, hub_id, "Top")
    child = await _create(client, ann, hub_id, "Child", parent_id=top)
    await _create(client, ann, hub_id, "Grandchild", parent_id=child)
    await _delete(client, ann, hub_id, top)

    restored = await _restore(client, admin, hub_id, child)

    assert (restored.status_code, restored.json()["parent_id"]) == (200, None)
    assert await _titles(client, ann, hub_id) == {"Child", "Grandchild"}
    (entry,) = (await _deleted_pages(client, admin, hub_id)).json()
    assert (entry["title"], entry["pages_under"]) == ("Top", 0)


async def test_restoring_is_refused_the_moment_the_time_has_passed_and_allowed_just_before(client: WikiClient):
    ctx = await _hub(client)
    hub_id, admin, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    late = await _create(client, ann, hub_id, "Late")
    in_time = await _create(client, ann, hub_id, "In time")
    await _delete(client, ann, hub_id, late)
    await _delete(client, ann, hub_id, in_time)

    client.clock.pass_(days=30, seconds=-1)
    assert (await _restore(client, admin, hub_id, in_time)).status_code == 200
    client.clock.pass_(seconds=1)

    assert (await _deleted_pages(client, admin, hub_id)).json() == []
    refused = await _restore(client, admin, hub_id, late)
    assert (refused.status_code, refused.json()["detail"]) == (404, "Page not found")
    assert await _titles(client, ann, hub_id) == {"In time"}


async def test_no_one_restores_a_page_that_is_not_deleted_or_does_not_exist(client: WikiClient):
    ctx = await _hub(client)
    hub_id, admin = ctx["hub_id"], ctx["tokens"]["admin"]
    living = await _create(client, admin, hub_id, "Living")

    assert (await _restore(client, admin, hub_id, living)).status_code == 404
    assert (await _restore(client, admin, hub_id, str(uuid.uuid4()))).status_code == 404


async def test_a_viewer_and_a_non_member_do_not_restore(client: WikiClient):
    ctx = await _hub(client)
    hub_id, tokens = ctx["hub_id"], ctx["tokens"]
    anns = await _create(client, tokens["ann"], hub_id, "Ann's")
    await _delete(client, tokens["ann"], hub_id, anns)

    statuses = {name: (await _restore(client, tokens[name], hub_id, anns)).status_code for name in ("vic", "otto")}

    assert statuses == {"vic": 404, "otto": 403}
    assert [e["title"] for e in (await _deleted_pages(client, tokens["admin"], hub_id)).json()] == ["Ann's"]


async def test_a_save_an_upload_and_a_new_child_page_aimed_at_a_deleted_page_are_refused(client: WikiClient):
    ctx = await _hub(client)
    hub_id, admin, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    page = await _create(client, ann, hub_id, "Doomed", content="as it was")
    await _delete(client, ann, hub_id, page)
    headers = auth_header(ann)
    page_url = f"/hubs/{hub_id}/pages/{page}"

    answers = {
        "save": await client.patch(page_url, headers=headers, json={"content": "lost"}),
        "move": await client.patch(page_url, headers=headers, json={"parent_id": None}),
        "delete": await client.delete(page_url, headers=headers),
        "upload": await client.post(
            f"{page_url}/attachments", headers=headers, files={"file": ("a.txt", b"x", "text/plain")}
        ),
        "child page": await client.post(
            f"/hubs/{hub_id}/pages", headers=headers, json={"title": "Orphan", "parent_id": page}
        ),
    }

    assert {what: resp.status_code for what, resp in answers.items()} == dict.fromkeys(answers, 404)
    assert answers["save"].json()["detail"] == "Page not found"
    restored = await _restore(client, admin, hub_id, page)
    assert (restored.json()["content"], restored.json()["attachments"]) == ("as it was", [])
    assert await _titles(client, ann, hub_id) == {"Doomed"}


async def test_restoring_a_version_deleting_an_attachment_and_moving_aimed_at_a_deleted_page_are_refused(
    client: WikiClient,
):
    ctx = await _hub(client)
    hub_id, admin, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    elsewhere = await _create(client, ann, hub_id, "Elsewhere")
    page = await _create(client, ann, hub_id, "Doomed", content="first")
    headers = auth_header(ann)
    page_url = f"/hubs/{hub_id}/pages/{page}"
    assert (await client.patch(page_url, headers=headers, json={"content": "second"})).status_code == 200
    first_version = (await client.get(f"{page_url}/versions", headers=headers)).json()[-1]["id"]
    attachment = await _attach(client, ann, hub_id, page)
    stored_bytes = client.storage.paths
    await _delete(client, ann, hub_id, page)

    answers = {
        "version restore": await client.post(f"{page_url}/versions/{first_version}/restore", headers=headers),
        "attachment delete": await client.delete(f"{page_url}/attachments/{attachment}", headers=headers),
        "new version": await client.post(
            f"{page_url}/attachments", headers=headers, files={"file": ("notes.txt", b"lost notes", "text/plain")}
        ),
        "move": await client.patch(page_url, headers=headers, json={"parent_id": elsewhere}),
    }

    assert {what: resp.status_code for what, resp in answers.items()} == dict.fromkeys(answers, 404)
    restored = (await _restore(client, admin, hub_id, page)).json()
    assert (restored["content"], restored["parent_id"]) == ("second", None)
    assert [(a["id"], a["version_count"]) for a in restored["attachments"]] == [(attachment, 1)]
    assert client.storage.paths == stored_bytes


async def test_a_page_cannot_be_moved_under_a_deleted_page(client: WikiClient):
    ctx = await _hub(client)
    hub_id, ann = ctx["hub_id"], ctx["tokens"]["ann"]
    moving = await _create(client, ann, hub_id, "Moving")
    gone = await _create(client, ann, hub_id, "Gone")
    await _delete(client, ann, hub_id, gone)

    resp = await client.patch(f"/hubs/{hub_id}/pages/{moving}", headers=auth_header(ann), json={"parent_id": gone})

    assert resp.status_code == 404, resp.text


def _as_json(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


async def _archive(client: AsyncClient, token: str, hub_id: str, act: str = "archive") -> None:
    resp = await client.post(f"/admin/hubs/{hub_id}/{act}", headers=auth_header(token))
    assert resp.status_code == 200, resp.text


async def test_in_an_archived_hub_the_list_answers_and_restoring_is_refused(client: WikiClient):
    ctx = await _hub(client)
    hub_id, admin = ctx["hub_id"], ctx["tokens"]["admin"]
    page = await _create(client, admin, hub_id, "Archived with the hub")
    await _delete(client, admin, hub_id, page)
    await _archive(client, admin, hub_id)

    assert [e["title"] for e in (await _deleted_pages(client, admin, hub_id)).json()] == ["Archived with the hub"]
    refused = await _restore(client, admin, hub_id, page)

    assert (refused.status_code, refused.json()["detail"]) == (403, "Hub is read-only")
    await _archive(client, admin, hub_id, "bring-back")
    assert (await _restore(client, admin, hub_id, page)).status_code == 200


async def test_a_deletion_whose_time_passed_while_the_hub_was_archived_cannot_be_restored_after_it_is_brought_back(
    client: WikiClient,
):
    ctx = await _hub(client)
    hub_id, admin = ctx["hub_id"], ctx["tokens"]["admin"]
    page = await _create(client, admin, hub_id, "Ran out")
    await _delete(client, admin, hub_id, page)
    await _archive(client, admin, hub_id)

    client.clock.pass_(days=30)
    await _archive(client, admin, hub_id, "bring-back")

    assert (await _restore(client, admin, hub_id, page)).status_code == 404
    assert (await _deleted_pages(client, admin, hub_id)).json() == []


# ---------- erasing in passing ----------


async def _stored(client: WikiClient, page_ids: list[str]) -> dict[str, int]:
    """What the database still holds of these pages: the pages, their versions, attachments and passages."""
    ids = [uuid.UUID(page_id) for page_id in page_ids]
    rows = {
        "pages": Page.id,
        "versions": PageVersion.page_id,
        "attachments": Attachment.page_id,
        "passages": PageChunk.page_id,
    }
    async with client.sessions() as session:
        return {name: await session.scalar(select(func.count()).where(column.in_(ids))) for name, column in rows.items()}


ERASED = {"pages": 0, "versions": 0, "attachments": 0, "passages": 0}


async def test_after_the_time_has_passed_the_next_deletion_in_the_wiki_erases_the_pages_with_everything_of_theirs(
    client: WikiClient,
):
    ctx = await _hub(client)
    hub_id, admin, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    top = await _create(client, ann, hub_id, "Top", content="tea ceremony")
    child = await _create(client, ann, hub_id, "Child", parent_id=top, content="green leaves")
    await _attach(client, ann, hub_id, child)
    await _attach(client, ann, hub_id, child, data=b"newer notes")
    assert len(client.storage.paths) == 2
    await _delete(client, ann, hub_id, top)
    stored = await _stored(client, [top, child])
    assert all(stored.values()), stored

    # A deletion just before the time has passed erases nothing.
    client.clock.pass_(days=30, seconds=-1)
    recent = await _create(client, ann, hub_id, "Recent")
    await _delete(client, ann, hub_id, recent)
    assert await _stored(client, [top, child]) == stored

    client.clock.pass_(seconds=1)
    elsewhere = (await create_hub(client, admin, "Elsewhere"))["id"]
    await _delete(client, admin, elsewhere, await _create(client, admin, elsewhere, "Anything"))

    assert await _stored(client, [top, child]) == ERASED
    assert client.storage.paths == []
    # A deletion with time left is untouched.
    assert [e["title"] for e in (await _deleted_pages(client, admin, hub_id)).json()] == ["Recent"]
    assert (await _restore(client, admin, hub_id, recent)).status_code == 200


async def test_asking_for_a_list_of_deleted_pages_erases_a_deletion_past_its_time_in_an_archived_hub_as_any_other(
    client: WikiClient,
):
    ctx = await _hub(client)
    hub_id, admin = ctx["hub_id"], ctx["tokens"]["admin"]
    page = await _create(client, admin, hub_id, "Archived with the hub", content="tea ceremony")
    await _attach(client, admin, hub_id, page)
    await _delete(client, admin, hub_id, page)
    await _archive(client, admin, hub_id)
    elsewhere = (await create_hub(client, admin, "Elsewhere"))["id"]
    client.clock.pass_(days=30)

    assert (await _deleted_pages(client, admin, elsewhere)).json() == []

    assert await _stored(client, [page]) == ERASED
    assert client.storage.paths == []


async def test_a_page_under_an_erased_page_whose_deletion_has_time_left_survives_at_the_top_of_the_hub(
    client: WikiClient,
):
    ctx = await _hub(client)
    hub_id, admin, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    parent = await _create(client, ann, hub_id, "Parent")
    child = await _create(client, ann, hub_id, "Child", parent_id=parent)
    grandchild = await _create(client, ann, hub_id, "Grandchild", parent_id=child)
    await _delete(client, ann, hub_id, child)
    # The period is shortened to one day before the parent is deleted.
    period = await client.put("/admin/period-of-restoring", json={"restorable_days": 1}, headers=auth_header(admin))
    assert period.status_code == 200, period.text
    await _delete(client, ann, hub_id, parent)
    client.clock.pass_(days=1)

    listed = (await _deleted_pages(client, admin, hub_id)).json()

    assert await _stored(client, [parent]) == ERASED
    assert [(e["title"], e["pages_under"], e["parent_is_deleted"]) for e in listed] == [("Child", 1, False)]
    restored = await _restore(client, admin, hub_id, child)
    assert (restored.status_code, restored.json()["parent_id"]) == (200, None)
    assert await _titles(client, ann, hub_id) == {"Child", "Grandchild"}
    grandchild_now = await client.get(f"/hubs/{hub_id}/pages/{grandchild}", headers=auth_header(ann))
    assert grandchild_now.json()["parent_id"] == child
