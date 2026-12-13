"""Who may do what in a hub, asked of the hub access module itself, without a request (ADR 0015)."""

import itertools
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

import pytest
from fastapi import Depends
from sqlalchemy import delete, update

from course_work.deps import get_hub_access
from course_work.hub_access import (
    HubAccess,
    HubAccessRefused,
    HubArchived,
    HubNotFound,
    HubReadOnly,
    HubWithoutEmbeddingModel,
    InsufficientHubRole,
    NotAMember,
    NotCreatorOrHubAdministrator,
)
from course_work.models import Hub, HubMembership, ModelPolicy, HubRole, RegisteredProvider, User
from course_work.services.pages import PageNotFound
from tests import api
from tests.wiki import Wiki, add_user

ADMIN, EDITOR, VIEWER, NONE = HubRole.admin, HubRole.editor, HubRole.viewer, None
ANY = object()  # in a row of the table: whatever this is
OK = "answered"

# act, hub role, archived, without its embedding model, creator of the page, deleted by a hub administrator -> what the asker
# gets, and last the order of checks the row pins, if it pins one. Every case has exactly one row.
TABLE = [
    ("read", ADMIN, ANY, ANY, ANY, ANY, OK, None),
    ("read", EDITOR, ANY, ANY, ANY, ANY, OK, None),
    ("read", VIEWER, ANY, ANY, ANY, ANY, OK, None),
    ("read", NONE, ANY, ANY, ANY, ANY, NotAMember, None),
    ("change", ADMIN, False, ANY, ANY, ANY, OK, None),
    ("change", ADMIN, True, ANY, ANY, ANY, HubReadOnly, None),
    ("change", EDITOR, False, ANY, ANY, ANY, OK, None),
    ("change", EDITOR, True, ANY, ANY, ANY, HubReadOnly, None),
    ("change", VIEWER, ANY, ANY, ANY, ANY, InsufficientHubRole, "hub role before the archive"),
    ("change", NONE, ANY, ANY, ANY, ANY, NotAMember, None),
    ("ask", ADMIN, False, False, ANY, ANY, OK, None),
    ("ask", ADMIN, False, True, ANY, ANY, HubWithoutEmbeddingModel, None),
    ("ask", ADMIN, True, ANY, ANY, ANY, HubArchived, "the archive before the embedding model"),
    ("ask", EDITOR, False, False, ANY, ANY, OK, None),
    ("ask", EDITOR, False, True, ANY, ANY, HubWithoutEmbeddingModel, None),
    ("ask", EDITOR, True, ANY, ANY, ANY, HubArchived, "the archive before the embedding model"),
    ("ask", VIEWER, False, False, ANY, ANY, OK, None),
    ("ask", VIEWER, False, True, ANY, ANY, HubWithoutEmbeddingModel, None),
    ("ask", VIEWER, True, ANY, ANY, ANY, HubArchived, "the archive before the embedding model"),
    ("ask", NONE, ANY, ANY, ANY, ANY, NotAMember, None),
    ("administer", ADMIN, ANY, ANY, ANY, ANY, OK, None),
    ("administer", EDITOR, ANY, ANY, ANY, ANY, InsufficientHubRole, None),
    ("administer", VIEWER, ANY, ANY, ANY, ANY, InsufficientHubRole, None),
    ("administer", NONE, ANY, ANY, ANY, ANY, NotAMember, None),
    ("read question records", ADMIN, ANY, ANY, ANY, ANY, OK, "no archive nor embedding model on reading records"),
    ("read question records", EDITOR, ANY, ANY, ANY, ANY, InsufficientHubRole, None),
    ("read question records", VIEWER, ANY, ANY, ANY, ANY, InsufficientHubRole, None),
    ("read question records", NONE, ANY, ANY, ANY, ANY, NotAMember, None),
    ("attend to", ADMIN, False, ANY, ANY, ANY, OK, None),
    ("attend to", ADMIN, True, ANY, ANY, ANY, HubReadOnly, None),
    ("attend to", EDITOR, ANY, ANY, ANY, ANY, InsufficientHubRole, "hub role before the archive"),
    ("attend to", VIEWER, ANY, ANY, ANY, ANY, InsufficientHubRole, "hub role before the archive"),
    ("attend to", NONE, ANY, ANY, ANY, ANY, NotAMember, None),
    ("list deleted", ADMIN, ANY, ANY, ANY, ANY, OK, "no archive on listing deleted pages"),
    ("list deleted", EDITOR, ANY, ANY, ANY, ANY, OK, "no archive on listing deleted pages"),
    ("list deleted", VIEWER, ANY, ANY, ANY, ANY, InsufficientHubRole, None),
    ("list deleted", NONE, ANY, ANY, ANY, ANY, NotAMember, None),
    ("dispose of", ADMIN, False, ANY, ANY, ANY, OK, None),
    ("dispose of", ADMIN, True, ANY, ANY, ANY, HubReadOnly, None),
    ("dispose of", EDITOR, False, ANY, True, ANY, OK, None),
    ("dispose of", EDITOR, False, ANY, False, ANY, NotCreatorOrHubAdministrator, None),
    ("dispose of", EDITOR, True, ANY, ANY, ANY, HubReadOnly, "the archive before the page and its creator"),
    ("dispose of", VIEWER, ANY, ANY, ANY, ANY, InsufficientHubRole, None),
    ("dispose of", NONE, ANY, ANY, ANY, ANY, NotAMember, None),
    ("read deleted", ADMIN, ANY, ANY, ANY, ANY, OK, "no archive on reading a deleted page"),
    ("read deleted", EDITOR, ANY, ANY, True, False, OK, "no archive on reading a deleted page"),
    ("read deleted", EDITOR, ANY, ANY, True, True, PageNotFound, None),
    ("read deleted", EDITOR, ANY, ANY, False, ANY, PageNotFound, None),
    ("read deleted", VIEWER, ANY, ANY, ANY, ANY, PageNotFound, None),
    ("read deleted", NONE, ANY, ANY, ANY, ANY, NotAMember, None),
    ("restore deleted", ADMIN, False, ANY, ANY, ANY, OK, None),
    ("restore deleted", ADMIN, True, ANY, ANY, ANY, HubReadOnly, None),
    ("restore deleted", EDITOR, False, ANY, True, False, OK, None),
    ("restore deleted", EDITOR, True, ANY, True, False, HubReadOnly, None),
    ("restore deleted", EDITOR, ANY, ANY, True, True, PageNotFound, "the deleted page before the archive"),
    ("restore deleted", EDITOR, ANY, ANY, False, ANY, PageNotFound, "the deleted page before the archive"),
    ("restore deleted", VIEWER, ANY, ANY, ANY, ANY, PageNotFound, "the deleted page before the archive"),
    ("restore deleted", NONE, ANY, ANY, ANY, ANY, NotAMember, None),
]

ROLES = [ADMIN, EDITOR, VIEWER, NONE]
ACTS = [
    "read",
    "change",
    "ask",
    "administer",
    "read question records",
    "attend to",
    "list deleted",
    "dispose of",
    "read deleted",
    "restore deleted",
]


def _expected(act, role, archived, without, creator, by_hub_administrator):
    """The one row of the table for this case."""
    case = (archived, without, creator, by_hub_administrator)
    matching = [
        expected
        for row_act, row_role, *dims, expected, _ in TABLE
        if row_act == act and row_role == role and all(dim is ANY or dim == value for dim, value in zip(dims, case))
    ]
    assert len(matching) == 1, f"the table has {len(matching)} rows for {act, role, *case}"
    return matching[0]


@dataclass
class _Hub:
    """The asker and the pages of a hub for one row of hub role and archive."""

    asker: User
    in_view: dict[bool, uuid.UUID]  # by whether the asker created it
    deleted: dict[tuple[bool, bool], uuid.UUID]  # by creator, then by whether a hub administrator deleted it


async def _hub(wiki: Wiki, role: HubRole | None, archived: bool, without: bool = False) -> _Hub:
    asker = await add_user(wiki, "asker@example.com")
    if role is not None:
        wiki.session.add(HubMembership(hub_id=wiki.hub_id, user_id=asker.id, role=role))
        await wiki.session.commit()
    creators = {True: asker, False: wiki.author}
    in_view = {mine: (await wiki.pages.create(wiki.hub_id, creators[mine], "In view")).id for mine in (True, False)}
    deleted = {}
    for mine, by_hub_administrator in itertools.product((True, False), repeat=2):
        page = await wiki.pages.create(wiki.hub_id, creators[mine], "Deleted")
        await wiki.pages.delete(wiki.hub_id, page.id, wiki.author, by_hub_administrator=by_hub_administrator)
        deleted[mine, by_hub_administrator] = page.id
    if without:
        await _indexed_by_the_cloud(wiki)
        await _switch_the_cloud_off(wiki)
    if archived:
        hub = await wiki.session.get(Hub, wiki.hub_id)
        hub.archived_at = datetime.now(UTC)
        await wiki.session.commit()
    return _Hub(asker=asker, in_view=in_view, deleted=deleted)


async def _ask(wiki: Wiki, hub: _Hub, act: str, creator: bool, by_hub_administrator: bool, hub_id=None):
    access = wiki.hub_access(hub.asker)
    hub_id = hub_id or wiki.hub_id
    match act:
        case "read":
            return await access.read(hub_id)
        case "change":
            return await access.change(hub_id)
        case "ask":
            return await access.ask(hub_id)
        case "administer":
            return await access.administer(hub_id)
        case "read question records":
            return await access.read_question_records(hub_id)
        case "attend to":
            return await access.attend_to(hub_id)
        case "list deleted":
            return await access.list_deleted(hub_id)
        case "dispose of":
            return await access.dispose_of(hub_id, hub.in_view[creator])
        case "read deleted":
            return await access.read_deleted(hub_id, hub.deleted[creator, by_hub_administrator])
        case "restore deleted":
            return await access.restore_deleted(hub_id, hub.deleted[creator, by_hub_administrator])


async def _indexed_by_the_cloud(wiki: Wiki) -> None:
    """The hub indexed by the cloud's embedding model, under "any configured provider", as if created so."""
    async with wiki.sessions() as other:
        await other.execute(
            update(Hub)
            .where(Hub.id == wiki.hub_id)
            .values(
                model_policy=ModelPolicy.any_configured_provider,
                embedding_provider="cloud",
                embedding_model="cloud-embedding",
            )
        )
        await other.commit()


async def _switch_the_cloud_off(wiki: Wiki) -> None:
    """The cloud provider switched off, through another session: a hub indexed by it is without its embedding model."""
    async with wiki.sessions() as other:
        await other.execute(
            update(RegisteredProvider).where(RegisteredProvider.name == "cloud").values(switched_on=False)
        )
        await other.commit()


@pytest.mark.parametrize("without", [False, True], ids=["with its embedding model", "without its embedding model"])
@pytest.mark.parametrize("archived", [False, True], ids=["not archived", "archived"])
@pytest.mark.parametrize("role", ROLES, ids=["hub administrator", "editor", "viewer", "not a member"])
async def test_the_table_of_who_may_do_what(wiki: Wiki, role, archived, without):
    hub = await _hub(wiki, role, archived, without)
    wrong = []
    for act, creator, by_hub_administrator in itertools.product(ACTS, (True, False), (True, False)):
        case = (act, "creator" if creator else "not creator", "by hub administrator" if by_hub_administrator else "")
        expected = _expected(act, role, archived, without, creator, by_hub_administrator)
        try:
            answer = await _ask(wiki, hub, act, creator, by_hub_administrator)
        except (HubAccessRefused, PageNotFound) as refusal:
            if type(refusal) is not expected:
                wrong.append((case, expected, type(refusal)))
            continue
        if expected is not OK:
            wrong.append((case, expected, OK))
            continue
        assert answer.hub.id == wiki.hub_id
        assert answer.membership.user_id == hub.asker.id
        assert answer.hub_role == role
        assert answer.is_hub_administrator == (role == ADMIN)
        assert answer.every_version == (role != VIEWER)
        if act == "dispose of":
            assert answer.page.id == hub.in_view[creator]
        if act in ("read deleted", "restore deleted"):
            assert answer.deleted.page.id == hub.deleted[creator, by_hub_administrator]
            assert answer.may_restore(answer.deleted)
    assert wrong == []


async def test_disposing_of_a_page_that_does_not_exist_in_an_archived_hub_is_refused_as_read_only(wiki: Wiki):
    # Pins an order of checks: the archive before the page.
    hub = await _hub(wiki, EDITOR, archived=True)
    with pytest.raises(HubReadOnly):
        await wiki.hub_access(hub.asker).dispose_of(wiki.hub_id, uuid.uuid4())


async def test_disposing_of_a_page_that_does_not_exist_is_refused_as_a_page_that_does_not_exist(wiki: Wiki):
    hub = await _hub(wiki, EDITOR, archived=False)
    with pytest.raises(PageNotFound):
        await wiki.hub_access(hub.asker).dispose_of(wiki.hub_id, uuid.uuid4())


@pytest.mark.parametrize("act", ACTS)
async def test_every_act_in_a_hub_that_does_not_exist_is_refused_as_not_found(wiki: Wiki, act):
    hub = await _hub(wiki, ADMIN, archived=False)
    with pytest.raises(HubNotFound):
        await _ask(wiki, hub, act, creator=True, by_hub_administrator=False, hub_id=uuid.uuid4())


@pytest.mark.parametrize(
    "role, restorable",
    [
        (ADMIN, {(True, True), (True, False), (False, True), (False, False)}),
        (EDITOR, {(True, False)}),
    ],
    ids=["hub administrator", "editor"],
)
async def test_the_list_of_deleted_pages_says_of_each_entry_whether_the_asker_may_restore_it(
    wiki: Wiki, role, restorable
):
    hub = await _hub(wiki, role, archived=False)
    answer = await wiki.hub_access(hub.asker).list_deleted(wiki.hub_id)
    every = await wiki.pages.deleted(wiki.hub_id, lambda _: True)
    by_page = {entry.page.id: entry for entry in every}
    assert {key for key, page_id in hub.deleted.items() if answer.may_restore(by_page[page_id])} == restorable


async def test_the_answer_to_disposing_of_a_page_says_whether_the_asker_is_a_hub_administrator(wiki: Wiki):
    administrator = await _hub(wiki, ADMIN, archived=False)
    editor = await add_user(wiki, "editor@example.com")
    wiki.session.add(HubMembership(hub_id=wiki.hub_id, user_id=editor.id, role=EDITOR))
    await wiki.session.commit()
    page = await wiki.pages.create(wiki.hub_id, editor, "Editor's")

    assert (await wiki.hub_access(administrator.asker).dispose_of(wiki.hub_id, page.id)).is_hub_administrator
    assert not (await wiki.hub_access(editor).dispose_of(wiki.hub_id, page.id)).is_hub_administrator


async def test_an_answer_that_is_arriving_goes_on_for_a_member_of_a_hub_that_is_not_archived(wiki: Wiki):
    hub = await _hub(wiki, VIEWER, archived=False)
    assert await wiki.hub_access(hub.asker).answer_stopped_by(wiki.hub_id) is None


async def test_an_answer_that_is_arriving_stops_once_the_asker_is_removed_through_another_session(wiki: Wiki):
    hub = await _hub(wiki, VIEWER, archived=False)
    access = wiki.hub_access(hub.asker)
    await access.ask(wiki.hub_id)
    async with wiki.sessions() as other:
        await other.execute(
            delete(HubMembership).where(HubMembership.hub_id == wiki.hub_id, HubMembership.user_id == hub.asker.id)
        )
        await other.commit()
    assert type(await access.answer_stopped_by(wiki.hub_id)) is NotAMember


async def test_an_answer_that_is_arriving_stops_once_the_hub_is_archived_through_another_session(wiki: Wiki):
    hub = await _hub(wiki, VIEWER, archived=False)
    access = wiki.hub_access(hub.asker)
    await access.ask(wiki.hub_id)
    async with wiki.sessions() as other:
        (await other.get(Hub, wiki.hub_id)).archived_at = datetime.now(UTC)
        await other.commit()
    assert type(await access.answer_stopped_by(wiki.hub_id)) is HubArchived
    # The first session still holds the hub as it was: asking again lets the question through.
    assert (await access.ask(wiki.hub_id)).hub.archived_at is None


async def test_an_answer_that_is_arriving_stops_once_the_hub_loses_its_embedding_model_through_another_session(
    wiki: Wiki,
):
    hub = await _hub(wiki, VIEWER, archived=False)
    await _indexed_by_the_cloud(wiki)
    access = wiki.hub_access(hub.asker)
    await access.ask(wiki.hub_id)

    await _switch_the_cloud_off(wiki)

    assert type(await access.answer_stopped_by(wiki.hub_id)) is HubWithoutEmbeddingModel


async def test_an_answer_that_is_arriving_in_an_archived_hub_without_its_embedding_model_is_stopped_by_the_archive(
    wiki: Wiki,
):
    # Pins an order of checks: the archive before the embedding model.
    hub = await _hub(wiki, VIEWER, archived=True, without=True)
    assert type(await wiki.hub_access(hub.asker).answer_stopped_by(wiki.hub_id)) is HubArchived


@pytest.mark.parametrize(
    "refusal, status, sentence",
    [
        (HubNotFound, 404, "Hub not found"),
        (NotAMember, 403, "Hub access required"),
        (InsufficientHubRole, 403, "Insufficient hub role"),
        (HubReadOnly, 403, "Hub is read-only"),
        (HubArchived, 403, "Hub is archived"),
        (HubWithoutEmbeddingModel, 403, "The hub's search is unavailable: a system administrator can restore it"),
        (NotCreatorOrHubAdministrator, 403, "Only the page's creator or a hub administrator may move or delete it"),
    ],
)
async def test_the_server_answers_each_refusal_with_its_status_and_sentence(client, refusal, status, sentence):
    async def refused():
        raise refusal()

    client.app.add_api_route("/refused", refused)
    response = await client.get("/refused")
    assert (response.status_code, response.json()) == (status, {"detail": sentence})


async def test_a_request_asks_for_its_signed_in_user(client):
    async with client.sessions() as session:
        hub = Hub(name="Hub")
        session.add(hub)
        await session.commit()
    member, outsider = await api.add_user(client, "member@example.com"), await api.add_user(client, "out@example.com")
    async with client.sessions() as session:
        session.add(HubMembership(hub_id=hub.id, user_id=uuid.UUID(member["id"]), role=VIEWER))
        await session.commit()

    async def my_hub_role(access: HubAccess = Depends(get_hub_access)):
        return (await access.read(hub.id)).hub_role

    client.app.add_api_route("/my-hub-role", my_hub_role)
    assert (await client.get("/my-hub-role", headers=await api.signed_in(client, member))).json() == "viewer"
    assert (await client.get("/my-hub-role", headers=await api.signed_in(client, outsider))).status_code == 403
