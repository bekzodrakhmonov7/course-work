"""Reading a deleted page before restoring it.

Whoever may restore a deleted page reads it as it was: its title, its content, the names of its
attachments, the deletion's facts and the tree of the pages under it that would come back. Everyone
else gets "not found", and the page's ordinary address answers "not found" to all.
"""

from httpx import AsyncClient, Response

from tests.api import WikiClient, auth_header
from tests.test_deleted_pages import _archive, _attach, _create, _delete, _hub


async def _read(client: AsyncClient, token: str, hub_id: str, page_id: str) -> Response:
    return await client.get(f"/hubs/{hub_id}/deleted-pages/{page_id}", headers=auth_header(token))


async def test_a_hub_administrator_reads_a_deleted_page_as_it_was_when_it_was_deleted(client: WikiClient):
    ctx = await _hub(client)
    hub_id, admin, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    page = await _create(client, ann, hub_id, "Draft", content="<p>First</p>")
    saved = await client.patch(
        f"/hubs/{hub_id}/pages/{page}", headers=auth_header(ann), json={"title": "Plan", "content": "<p>Second</p>"}
    )
    assert saved.status_code == 200, saved.text
    await _attach(client, ann, hub_id, page, "notes.txt")
    await _delete(client, ann, hub_id, page)

    read = await _read(client, admin, hub_id, page)

    assert read.status_code == 200, read.text
    body = read.json()
    assert (body["id"], body["title"], body["content"]) == (page, "Plan", "<p>Second</p>")
    assert [a["filename"] for a in body["attachments"]] == ["notes.txt"]
    assert (body["deleted_by"]["full_name"], body["deleted_with"], body["parent_is_deleted"]) == ("Ann", None, False)
    assert body["child_pages"] == []


async def test_reading_is_open_to_exactly_those_who_may_restore_the_page(client: WikiClient):
    ctx = await _hub(client)
    hub_id, tokens = ctx["hub_id"], ctx["tokens"]
    by_ann = await _create(client, tokens["ann"], hub_id, "Ann's")
    by_boris = await _create(client, tokens["boris"], hub_id, "Boris's")
    deleted_by_admin = await _create(client, tokens["ann"], hub_id, "Ann's, deleted by the hub administrator")
    await _delete(client, tokens["ann"], hub_id, by_ann)
    await _delete(client, tokens["boris"], hub_id, by_boris)
    await _delete(client, tokens["admin"], hub_id, deleted_by_admin)

    answers = {
        name: [(await _read(client, tokens[name], hub_id, page)).status_code for page in (by_ann, by_boris, deleted_by_admin)]
        for name in ("admin", "ann", "boris", "vic", "otto")
    }

    assert answers == {
        "admin": [200, 200, 200],
        "ann": [200, 404, 404],
        "boris": [404, 200, 404],
        "vic": [404, 404, 404],
        "otto": [403, 403, 403],
    }


async def test_the_pages_under_it_that_would_come_back_are_a_tree_and_each_is_read_the_same_way(client: WikiClient):
    ctx = await _hub(client)
    hub_id, admin, ann, boris = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"], ctx["tokens"]["boris"]
    handbook = await _create(client, ann, hub_id, "Handbook")
    chapter = await _create(client, boris, hub_id, "Chapter", parent_id=handbook)
    section = await _create(client, ann, hub_id, "Section", parent_id=chapter)
    await _create(client, ann, hub_id, "Appendix", parent_id=handbook)
    deleted_earlier = await _create(client, ann, hub_id, "Deleted earlier", parent_id=handbook)
    await _delete(client, ann, hub_id, deleted_earlier)
    await _delete(client, ann, hub_id, handbook)

    def titles(nodes: list[dict]) -> list:
        return [(node["title"], node["may_restore"], titles(node["child_pages"])) for node in nodes]

    as_admin = (await _read(client, admin, hub_id, handbook)).json()
    as_ann = (await _read(client, ann, hub_id, handbook)).json()

    assert titles(as_admin["child_pages"]) == [
        ("Appendix", True, []),
        ("Chapter", True, [("Section", True, [])]),
    ]
    # The tree shows Ann every page that would come back; she reads only those she may restore.
    assert titles(as_ann["child_pages"]) == [
        ("Appendix", True, []),
        ("Chapter", False, [("Section", True, [])]),
    ]
    chapter_read = (await _read(client, boris, hub_id, chapter)).json()
    assert (chapter_read["title"], chapter_read["deleted_with"], chapter_read["parent_is_deleted"]) == (
        "Chapter",
        "Handbook",
        True,
    )
    assert titles(chapter_read["child_pages"]) == [("Section", False, [])]
    assert (await _read(client, ann, hub_id, section)).json()["deleted_with"] == "Handbook"
    assert (await _read(client, ann, hub_id, chapter)).status_code == 404


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


async def test_an_image_of_a_deleted_page_is_served_to_those_who_may_restore_it_and_a_document_to_nobody(
    client: WikiClient,
):
    ctx = await _hub(client)
    hub_id, tokens = ctx["hub_id"], ctx["tokens"]
    page = await _create(client, tokens["ann"], hub_id, "Ann's")
    image = await client.post(
        f"/hubs/{hub_id}/pages/{page}/attachments",
        headers=auth_header(tokens["ann"]),
        files={"file": ("pic.png", PNG, "image/png")},
    )
    assert image.status_code == 201, image.text
    document = await _attach(client, tokens["ann"], hub_id, page, "notes.txt")
    await _delete(client, tokens["ann"], hub_id, page)

    async def download(name: str, attachment_id: str) -> Response:
        return await client.get(
            f"/hubs/{hub_id}/pages/{page}/attachments/{attachment_id}/download", headers=auth_header(tokens[name])
        )

    image_answers = {name: (await download(name, image.json()["id"])).status_code for name in tokens}
    document_answers = {name: (await download(name, document)).status_code for name in tokens}

    assert image_answers == {"admin": 200, "ann": 200, "boris": 404, "vic": 404, "otto": 403}
    assert document_answers == {"admin": 404, "ann": 404, "boris": 404, "vic": 404, "otto": 403}
    served = await download("ann", image.json()["id"])
    assert (served.content, served.headers["content-type"]) == (PNG, "image/png")
    assert served.headers["content-security-policy"] == "sandbox; default-src 'none'"


async def test_the_version_history_and_the_ordinary_address_of_a_deleted_page_answer_not_found_to_all(
    client: WikiClient,
):
    ctx = await _hub(client)
    hub_id, tokens = ctx["hub_id"], ctx["tokens"]
    page = await _create(client, tokens["ann"], hub_id, "Ann's")
    await _delete(client, tokens["ann"], hub_id, page)

    for name in ("admin", "ann"):
        assert (await _read(client, tokens[name], hub_id, page)).status_code == 200
        for url in (f"/hubs/{hub_id}/pages/{page}", f"/hubs/{hub_id}/pages/{page}/versions"):
            assert (await client.get(url, headers=auth_header(tokens[name]))).status_code == 404


async def test_in_an_archived_hub_a_deleted_page_is_still_read(client: WikiClient):
    ctx = await _hub(client)
    hub_id, admin, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    page = await _create(client, ann, hub_id, "Ann's")
    await _delete(client, ann, hub_id, page)
    await _archive(client, admin, hub_id)

    for token in (admin, ann):
        assert (await _read(client, token, hub_id, page)).json()["title"] == "Ann's"
