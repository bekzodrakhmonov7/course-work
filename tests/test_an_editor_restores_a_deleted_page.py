"""An editor restores a deleted page they created (docs/adr/0012).

A current editor of the hub lists and restores a deleted page they created, unless the deletion was made
by a hub administrator; what counts is the hub role the person had when they deleted. Restoring takes a
single page out of a deletion, with the pages under it of the same deletion, whoever created those.
"""

from tests.api import WikiClient, auth_header
from tests.hubs import add_member, remove_member
from tests.test_deleted_pages import _create, _delete, _deleted_pages, _hub, _restore, _titles


async def test_an_editor_lists_and_restores_a_page_they_created_and_deleted_and_another_editor_does_not(
    client: WikiClient,
):
    ctx = await _hub(client)
    hub_id, ann, boris = ctx["hub_id"], ctx["tokens"]["ann"], ctx["tokens"]["boris"]
    page = await _create(client, ann, hub_id, "Ann's")
    await _delete(client, ann, hub_id, page)

    listed = await _deleted_pages(client, boris, hub_id)
    assert (listed.status_code, listed.json()) == (200, [])
    assert (await _restore(client, boris, hub_id, page)).status_code == 404

    (entry,) = (await _deleted_pages(client, ann, hub_id)).json()
    assert (entry["id"], entry["title"], entry["deleted_with"]) == (page, "Ann's", None)
    assert (await _restore(client, ann, hub_id, page)).status_code == 200
    assert await _titles(client, boris, hub_id) == {"Ann's"}


async def test_an_editor_whose_page_went_with_another_editors_page_restores_it_to_the_top_of_the_hub(
    client: WikiClient,
):
    ctx = await _hub(client)
    hub_id, ann, boris = ctx["hub_id"], ctx["tokens"]["ann"], ctx["tokens"]["boris"]
    handbook = await _create(client, ann, hub_id, "Handbook")
    chapter = await _create(client, boris, hub_id, "Chapter", parent_id=handbook)
    await _create(client, ann, hub_id, "Section", parent_id=chapter)
    await _create(client, ann, hub_id, "Appendix", parent_id=handbook)
    await _delete(client, ann, hub_id, handbook)

    (entry,) = (await _deleted_pages(client, boris, hub_id)).json()
    assert (entry["id"], entry["deleted_with"], entry["deleted_by"]["full_name"]) == (chapter, "Handbook", "Ann")
    assert (entry["pages_under"], entry["parent_is_deleted"]) == (1, True)

    restored = await _restore(client, boris, hub_id, chapter)

    assert (restored.status_code, restored.json()["parent_id"]) == (200, None)
    assert await _titles(client, boris, hub_id) == {"Chapter", "Section"}
    assert (await _deleted_pages(client, boris, hub_id)).json() == []
    # Restoring the page above it later brings back the rest and leaves the restored page where it is.
    assert (await _restore(client, ann, hub_id, handbook)).status_code == 200
    assert await _titles(client, boris, hub_id) == {"Handbook", "Appendix", "Chapter", "Section"}
    page = await client.get(f"/hubs/{hub_id}/pages/{chapter}", headers=auth_header(boris))
    assert page.json()["parent_id"] is None


async def test_each_editor_has_one_entry_for_their_topmost_page_inside_a_deletion(client: WikiClient):
    ctx = await _hub(client)
    hub_id, ann, boris = ctx["hub_id"], ctx["tokens"]["ann"], ctx["tokens"]["boris"]
    dept = await _create(client, ann, hub_id, "Dept")
    budget = await _create(client, boris, hub_id, "Budget", parent_id=dept)
    await _create(client, ann, hub_id, "Estimate", parent_id=budget)
    await _delete(client, ann, hub_id, dept)

    entries = {
        name: [(e["title"], e["deleted_with"]) for e in (await _deleted_pages(client, token, hub_id)).json()]
        for name, token in [("ann", ann), ("boris", boris), ("admin", ctx["tokens"]["admin"])]
    }

    assert entries == {"ann": [("Dept", None)], "boris": [("Budget", "Dept")], "admin": [("Dept", None)]}


async def test_a_page_deleted_by_a_hub_administrator_is_listed_for_and_restored_by_no_editor_its_creator_included(
    client: WikiClient,
):
    ctx = await _hub(client)
    hub_id, admin, ann = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"]
    page = await _create(client, ann, hub_id, "Ann's")
    await _delete(client, admin, hub_id, page)

    assert (await _deleted_pages(client, ann, hub_id)).json() == []
    assert (await _restore(client, ann, hub_id, page)).status_code == 404
    assert [e["title"] for e in (await _deleted_pages(client, admin, hub_id)).json()] == ["Ann's"]


async def test_what_counts_is_the_hub_role_the_person_had_when_they_deleted_and_the_one_they_have_now(
    client: WikiClient,
):
    ctx = await _hub(client)
    hub_id, admin, boris, boris_id = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["boris"], ctx["ids"]["boris"]
    as_editor = await _create(client, boris, hub_id, "Deleted as editor")
    as_hub_administrator = await _create(client, boris, hub_id, "Deleted as hub administrator")
    await _delete(client, boris, hub_id, as_editor)
    await add_member(client, admin, hub_id, boris_id, "admin")
    await _delete(client, boris, hub_id, as_hub_administrator)

    # Now a hub administrator, he restores what he deleted as an editor.
    assert (await _restore(client, boris, hub_id, as_editor)).status_code == 200
    await _delete(client, boris, hub_id, as_editor)
    await add_member(client, admin, hub_id, boris_id, "editor")

    # Now an editor, he does not restore what he deleted as a hub administrator.
    assert [e["title"] for e in (await _deleted_pages(client, boris, hub_id)).json()] == []
    assert (await _restore(client, boris, hub_id, as_hub_administrator)).status_code == 404


async def test_an_editor_lowered_to_viewer_or_removed_neither_lists_nor_restores_until_made_an_editor_again(
    client: WikiClient,
):
    ctx = await _hub(client)
    hub_id, admin, ann, ann_id = ctx["hub_id"], ctx["tokens"]["admin"], ctx["tokens"]["ann"], ctx["ids"]["ann"]
    page = await _create(client, ann, hub_id, "Ann's")
    await _delete(client, ann, hub_id, page)

    await add_member(client, admin, hub_id, ann_id, "viewer")
    assert (await _deleted_pages(client, ann, hub_id)).status_code == 403
    assert (await _restore(client, ann, hub_id, page)).status_code == 404

    assert (await remove_member(client, admin, hub_id, ann_id)).status_code == 204
    assert (await _deleted_pages(client, ann, hub_id)).status_code == 403
    assert (await _restore(client, ann, hub_id, page)).status_code == 403

    await add_member(client, admin, hub_id, ann_id, "editor")
    assert [e["title"] for e in (await _deleted_pages(client, ann, hub_id)).json()] == ["Ann's"]
    assert (await _restore(client, ann, hub_id, page)).status_code == 200
