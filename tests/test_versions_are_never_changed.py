"""The database itself keeps a page version and an attachment version as they were saved, whoever asks, the superuser
every test connects as included: what a version holds is never updated, a version is never truncated nor deleted on its
own, and goes only with its page or attachment. Only the marks the wiki moves are changed: which version is the newest,
that a version has been current (never taken back), and an author who no longer exists.

Versions are made over HTTP; they are changed in plain SQL, as nothing in the wiki does.
"""

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from tests.api import WikiClient, auth_header, run_the_worker
from tests.test_auth_hubs_pages import _setup_hub_with_members


async def _versions(client: WikiClient) -> tuple[str, dict]:
    """A page of two versions with an attachment of two versions, all made current in turn; the page's address and
    its editor's header."""
    ctx = await _setup_hub_with_members(client)
    editor = auth_header(ctx["editor_token"])
    pages_url = f"/hubs/{ctx['hub_id']}/pages"
    page = await client.post(pages_url, headers=editor, json={"title": "Plans", "content": "kiwi"})
    assert page.status_code == 201, page.text
    page_url = f"{pages_url}/{page.json()['id']}"
    for name, body in [("notes.txt", b"plum"), ("notes.txt", b"pear")]:
        uploaded = await client.post(f"{page_url}/attachments", headers=editor, files={"file": (name, body, "text/plain")})
        assert uploaded.status_code == 201, uploaded.text
        await run_the_worker(client)
    changed = await client.patch(page_url, headers=editor, json={"content": "mango"})
    assert changed.status_code == 200, changed.text
    await run_the_worker(client)
    return page_url, editor


async def _run(client: WikiClient, sql: str) -> None:
    async with client.sessions() as db:
        await db.execute(text(sql))
        await db.commit()


async def _rows(client: WikiClient, sql: str) -> list[tuple]:
    async with client.sessions() as db:
        return [tuple(row) for row in await db.execute(text(sql))]


_PAGE_VERSIONS = "SELECT version_number, title, content, has_been_current FROM page_versions ORDER BY version_number"
_ATTACHMENT_VERSIONS = (
    "SELECT version_number, content_type, file_size, storage_path, has_been_current FROM attachment_versions "
    "ORDER BY version_number"
)


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE page_versions SET content = 'changed'",
        "UPDATE page_versions SET title = 'changed'",
        "UPDATE page_versions SET version_number = version_number + 10",
        "UPDATE page_versions SET created_at = now() - interval '1 day'",
        "UPDATE page_versions SET has_been_current = false",
        "UPDATE page_versions SET created_by_id = (SELECT id FROM users WHERE email = 'viewer@example.com')",
        "DELETE FROM page_versions",
        "TRUNCATE page_versions CASCADE",
        "UPDATE attachment_versions SET storage_path = 'elsewhere'",
        "UPDATE attachment_versions SET file_size = 1, content_type = 'text/html'",
        "UPDATE attachment_versions SET has_been_current = false",
        "DELETE FROM attachment_versions",
        "TRUNCATE attachment_versions CASCADE",
    ],
)
async def test_a_version_is_neither_changed_truncated_nor_deleted_on_its_own(client: WikiClient, sql):
    await _versions(client)
    page_versions, attachment_versions = await _rows(client, _PAGE_VERSIONS), await _rows(client, _ATTACHMENT_VERSIONS)

    with pytest.raises(DBAPIError, match="versions are never changed"):
        await _run(client, sql)

    assert await _rows(client, _PAGE_VERSIONS) == page_versions
    assert await _rows(client, _ATTACHMENT_VERSIONS) == attachment_versions


async def test_the_marks_the_wiki_moves_are_changed_and_nothing_else(client: WikiClient):
    page_url, editor = await _versions(client)
    # A third version, not yet current.
    assert (await client.patch(page_url, headers=editor, json={"content": "lime"})).status_code == 200

    await _run(client, "UPDATE page_versions SET is_latest = (version_number = 1)")
    await _run(client, "UPDATE page_versions SET has_been_current = true")
    await _run(client, "UPDATE page_versions SET created_by_id = NULL")
    await _run(client, "UPDATE attachment_versions SET created_by_id = NULL")

    assert set(await _rows(client, "SELECT version_number = 1, is_latest, has_been_current, created_by_id FROM page_versions")) == {
        (True, True, True, None),
        (False, False, True, None),
    }
    assert await _rows(client, "SELECT created_by_id FROM attachment_versions") == [(None,), (None,)]


async def test_a_version_goes_with_its_attachment_and_its_page(client: WikiClient):
    await _versions(client)

    await _run(client, "DELETE FROM attachments")
    assert await _rows(client, _ATTACHMENT_VERSIONS) == []

    await _run(client, "DELETE FROM pages")
    assert await _rows(client, _PAGE_VERSIONS) == []
