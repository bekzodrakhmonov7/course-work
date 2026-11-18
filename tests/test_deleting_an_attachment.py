"""An attachment is deleted from its page as a whole: every version goes, with its bytes and its passages.

Through the HTTP API, as an editor, a hub administrator or a viewer. The passages go with the attachment in the
request itself; the bytes go afterwards, as the request's deferred work.
"""

import uuid

import pytest
from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import attachment_limits, get_attachments, get_db
from course_work.models import Attachment, AttachmentVersion
from course_work.services.attachments import Attachments
from tests.api import WikiClient, auth_header
from tests.fakes import Deferred
from tests.test_auth_hubs_pages import _setup_hub_with_members


async def _page_with_notes(client: WikiClient) -> dict:
    """A hub with a hub administrator, an editor and a viewer; the editor uploaded notes.txt to its page.

    notes.txt has two versions, the second current and in the search index.
    """
    ctx = await _setup_hub_with_members(client)
    editor = auth_header(ctx["editor_token"])
    pages_url = f"/hubs/{ctx['hub_id']}/pages"
    page = await client.post(pages_url, headers=editor, json={"title": "Plans", "content": ""})
    assert page.status_code == 201, page.text
    attachments_url = f"{pages_url}/{page.json()['id']}/attachments"
    uploaded = await client.post(attachments_url, headers=editor, files={"file": ("notes.txt", b"kiwi|plum", "text/plain")})
    assert uploaded.status_code == 201, uploaded.text
    attachment_id = uuid.UUID(uploaded.json()["id"])
    await _add_a_version(client, attachment_id, b"mango|pear")
    ctx = {**ctx, "attachments_url": attachments_url, "attachment_url": f"{attachments_url}/{attachment_id}"}
    versions = await client.get(f"{ctx['attachment_url']}/versions", headers=editor)
    assert [v["version_number"] for v in versions.json()] == [2, 1]
    assert await _found(client, ctx) == ["mango", "pear"]
    return ctx


async def _add_a_version(client: WikiClient, attachment_id: uuid.UUID, data: bytes) -> None:
    """Give the attachment a second version, current and indexed, as uploading its name again will.

    shortcut: written straight to the database, since no upload adds a version yet (ticket 04 of attachments).
    """
    async with client.sessions() as session:
        attachment = await session.get(Attachment, attachment_id)
        version = AttachmentVersion(
            attachment_id=attachment_id,
            version_number=2,
            content_type="text/plain",
            file_size=len(data),
            storage_path=f"versions/{uuid.uuid4()}",
        )
        await client.storage.upload_file(version.storage_path, data)
        session.add(version)
        await session.flush()
        attachment.current_version_id = version.id
        await session.commit()
    await client.search_index.sync_attachment(attachment_id)


async def _found(client: WikiClient, ctx: dict) -> list[str]:
    """Every passage a search of the hub finds, as sorted text."""
    return sorted(p.text for p in await client.search_index.search("anything", [uuid.UUID(ctx["hub_id"])], limit=50))


def _holding_back_deferred_work(client: WikiClient) -> Deferred:
    """From now on the requests' deferred work for attachments waits until the test runs it."""
    deferred = Deferred()

    def attachments(session: AsyncSession = Depends(get_db)) -> Attachments:
        return Attachments(
            session,
            search_index=client.search_index,
            storage=client.storage,
            defer=deferred,
            limits=attachment_limits(),
        )

    client.app.dependency_overrides[get_attachments] = attachments
    return deferred


@pytest.mark.parametrize("hub_role", ["admin", "editor"])
async def test_deleting_an_attachment_takes_every_version_and_their_bytes(client: WikiClient, hub_role: str):
    ctx = await _page_with_notes(client)
    headers = auth_header(ctx[f"{hub_role}_token"])
    assert len(client.storage.paths) == 2

    deleted = await client.delete(ctx["attachment_url"], headers=headers)

    assert deleted.status_code == 204, deleted.text
    assert (await client.get(ctx["attachments_url"], headers=headers)).json() == []
    for url in (
        f"{ctx['attachment_url']}/download",
        f"{ctx['attachment_url']}/versions",
        f"{ctx['attachment_url']}/versions/1/download",
        f"{ctx['attachment_url']}/versions/2/download",
    ):
        gone = await client.get(url, headers=headers)
        assert (gone.status_code, gone.json()["detail"]) == (404, "Attachment not found"), url
    assert client.storage.paths == []


async def test_no_search_finds_a_passage_of_a_deleted_attachment_before_the_deferred_work_runs_or_after(
    client: WikiClient,
):
    ctx = await _page_with_notes(client)
    deferred = _holding_back_deferred_work(client)

    deleted = await client.delete(ctx["attachment_url"], headers=auth_header(ctx["editor_token"]))

    assert deleted.status_code == 204, deleted.text
    assert deferred.pending > 0
    assert await _found(client, ctx) == []
    # Until the deferred work runs, the bytes are still in storage, and nothing refers to them.
    assert len(client.storage.paths) == 2

    await deferred.run()

    assert await _found(client, ctx) == []
    assert client.storage.paths == []


async def test_a_viewer_is_refused_and_the_attachment_stays_as_it_was(client: WikiClient):
    ctx = await _page_with_notes(client)
    headers = auth_header(ctx["viewer_token"])

    refused = await client.delete(ctx["attachment_url"], headers=headers)

    assert (refused.status_code, refused.json()["detail"]) == (403, "Insufficient hub role")
    [listed] = (await client.get(ctx["attachments_url"], headers=headers)).json()
    assert (listed["filename"], listed["version_count"]) == ("notes.txt", 2)
    for number, data in ((1, b"kiwi|plum"), (2, b"mango|pear")):
        kept = await client.get(f"{ctx['attachment_url']}/versions/{number}/download", headers=headers)
        assert (kept.status_code, kept.content) == (200, data)
    assert await _found(client, ctx) == ["mango", "pear"]
    assert len(client.storage.paths) == 2


async def test_no_route_deletes_one_version(client: WikiClient):
    ctx = await _page_with_notes(client)
    headers = auth_header(ctx["editor_token"])

    for url in (f"{ctx['attachment_url']}/versions/1", f"{ctx['attachment_url']}/versions/1/download"):
        refused = await client.delete(url, headers=headers)
        assert refused.status_code in (404, 405), url

    versions = await client.get(f"{ctx['attachment_url']}/versions", headers=headers)
    assert [v["version_number"] for v in versions.json()] == [2, 1]
