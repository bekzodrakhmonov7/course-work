"""The second line of SR-04: the database's own rules, under the accounts the wiki connects as (docs/adr/0021).

Each test arranges as the owner, whom no rule binds, and then tries what an account of the wiki can do, as that
account: what it must find, and what it must be refused even though the application's own check is taken away.
"""

import ast
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError

from course_work.database import (
    UPKEEP_CALLERS,
    Base,
    UnboundAccount,
    act_for,
    asking_in,
    refuse_an_unbound_account,
)
from course_work.models import (
    ChatSession,
    Deletion,
    GlobalRole,
    Hub,
    HubMembership,
    HubRole,
    Page,
    PageVersion,
    QuestionEnd,
    QuestionRecord,
    User,
)
from course_work.security_events import EventType, record
from tests.accounts import ACCOUNTS, sessions_as
from tests.fakes import make_search_index
from tests.test_search_index import add_hub, add_page, index_page

COURSE_WORK = Path(__file__).parent.parent / "course_work"


async def _user(sessions, email: str = "asker@example.com") -> uuid.UUID:
    async with sessions() as session:
        user = User(email=email, password_hash="x", full_name=email)
        session.add(user)
        await session.commit()
        return user.id


async def _member(sessions, hub_id: uuid.UUID, user_id: uuid.UUID, role: HubRole = HubRole.viewer) -> None:
    async with sessions() as session:
        session.add(HubMembership(hub_id=hub_id, user_id=user_id, role=role))
        await session.commit()


async def _texts_as(
    sessions,
    account: str,
    asker: uuid.UUID | None,
    statement: str = "SELECT content FROM page_chunks",
    *,
    chat_session: uuid.UUID | None = None,
):
    async with sessions_as(sessions, account)() as session:
        if asker is not None:
            await act_for(session, asker)
        if chat_session is not None:
            await asking_in(session, chat_session)
        return sorted(row[0] for row in await session.execute(text(statement)))


@dataclass
class Leaky:
    asker: uuid.UUID
    # The asker's chat session in "Theirs", where the question is asked; another of theirs in "Also theirs"; and a
    # stranger's in "Theirs".
    chat: uuid.UUID
    chat_elsewhere: uuid.UUID
    strangers_chat: uuid.UUID
    every_hub: list[uuid.UUID]


async def _chat(sessions, user_id: uuid.UUID, hub_id: uuid.UUID) -> uuid.UUID:
    async with sessions() as session:
        chat = ChatSession(user_id=user_id, hub_id=hub_id)
        session.add(chat)
        await session.commit()
        return chat.id


@pytest.fixture
async def leaky(sessions) -> Leaky:
    """Passages of every kind a question asked in the hub "Theirs" must never be given: of a hub the asker is not a
    member of, of another hub they are a member of, of an archived hub they are a member of, of a deleted page and of a
    version no longer current; and one it must: of a current version of a page in view of "Theirs". Indexed by the
    worker, under its account."""
    worker_index = make_search_index(sessions_as(sessions, "worker"))
    asker, stranger = await _user(sessions), await _user(sessions, "stranger@example.com")
    theirs, also_theirs = await add_hub(sessions, "Theirs"), await add_hub(sessions, "Also theirs")
    others, archived = await add_hub(sessions, "Others"), await add_hub(sessions, "Archived")
    for hub_id in (theirs, also_theirs, archived):
        await _member(sessions, hub_id, asker)
    await _member(sessions, theirs, stranger)
    pages = {
        "tea current": theirs,
        "tea of their other hub": also_theirs,
        "tea of another hub": others,
        "tea of an archived hub": archived,
        "tea of a deleted page": theirs,
        "tea of an old version": theirs,
    }
    ids = {}
    for content, hub_id in pages.items():
        ids[content] = await add_page(sessions, hub_id, content)
        await index_page(worker_index, sessions, ids[content])
    async with sessions() as session:
        await session.execute(update(Hub).where(Hub.id == archived).values(archived_at=datetime.now(UTC)))
        deletion = Deletion(
            hub_id=theirs, deleted_at=datetime.now(UTC), by_hub_administrator=False,
            restorable_until=datetime.now(UTC) + timedelta(days=30),
        )
        session.add(deletion)
        await session.flush()
        await session.execute(update(Page).where(Page.id == ids["tea of a deleted page"]).values(deletion_id=deletion.id))
        # A newer version made current while the passages of the old one stay: what a mistake of the worker would leave.
        page_id = ids["tea of an old version"]
        newer = PageVersion(page_id=page_id, version_number=2, title="Page", content="tea, rewritten", is_latest=True)
        session.add(newer)
        await session.flush()
        await session.execute(update(Page).where(Page.id == page_id).values(current_version_id=newer.id))
        await session.commit()
    assert len(await _texts_as(sessions, "owner", None)) == 6
    return Leaky(
        asker=asker,
        chat=await _chat(sessions, asker, theirs),
        chat_elsewhere=await _chat(sessions, asker, also_theirs),
        strangers_chat=await _chat(sessions, stranger, theirs),
        every_hub=[theirs, also_theirs, others, archived],
    )


async def test_the_apis_account_reads_no_passage_unless_told_who_asks_and_where(sessions, leaky):
    assert await _texts_as(sessions, "api", None) == []
    assert await _texts_as(sessions, "api", None, chat_session=leaky.chat) == []
    # A member of every hub with passages in view, but asking nowhere.
    assert await _texts_as(sessions, "api", leaky.asker) == []


async def test_the_apis_account_reads_only_current_passages_in_view_of_the_hub_the_question_is_asked_in(
    sessions, leaky
):
    # No filter of the application's: every passage the database holds is asked for.
    assert await _texts_as(sessions, "api", leaky.asker, chat_session=leaky.chat) == ["tea current"]
    assert await _texts_as(sessions, "api", leaky.asker, chat_session=leaky.chat_elsewhere) == ["tea of their other hub"]


async def test_another_persons_chat_session_opens_no_passage(sessions, leaky):
    assert await _texts_as(sessions, "api", leaky.asker, chat_session=leaky.strangers_chat) == []


async def test_a_search_told_to_look_in_every_hub_finds_only_the_hub_the_question_is_asked_in(sessions, leaky):
    """The leakage test of Section 2.11: the application's hub filter is wrong (it names another hub of the asker's,
    hubs the asker is not in, and an archived one), and the database still gives nothing from outside the current,
    visible content of the hub of the chat session the question is asked in."""
    index = make_search_index(sessions_as(sessions, "api"))
    found = await index.search("tea", leaky.every_hub, limit=50, asker=leaky.asker, chat_session=leaky.chat)
    assert [passage.text for passage in found] == ["tea current"]
    nowhere = await index.search("tea", leaky.every_hub, limit=50, asker=leaky.asker)
    assert list(nowhere) == []
    nobody = await index.search("tea", leaky.every_hub, limit=50)
    assert list(nobody) == []


async def test_a_hubs_pages_and_versions_are_its_members_alone(sessions, leaky):
    stranger = await _user(sessions, "someone@example.com")
    titles = "SELECT content FROM page_versions"
    # Of the three hubs they are a member of, the archived one's too: only its passages are out of the asker's reach.
    assert len(await _texts_as(sessions, "api", leaky.asker, titles)) == 6
    assert await _texts_as(sessions, "api", stranger, titles) == []
    assert await _texts_as(sessions, "api", None, "SELECT content FROM pages") == []


async def test_a_chat_session_is_its_askers_alone(sessions):
    asker, other = await _user(sessions), await _user(sessions, "other@example.com")
    hub_id = await add_hub(sessions)
    await _member(sessions, hub_id, asker)
    await _member(sessions, hub_id, other)
    async with sessions() as session:
        session.add(ChatSession(user_id=asker, hub_id=hub_id, title="Mine"))
        await session.commit()
    statement = "SELECT title FROM chat_sessions"
    assert await _texts_as(sessions, "api", asker, statement) == ["Mine"]
    assert await _texts_as(sessions, "api", other, statement) == []


async def _a_question_record(sessions, *, kept_until: datetime) -> uuid.UUID:
    asker, hub_id = await _user(sessions, f"{uuid.uuid4().hex}@example.com"), await add_hub(sessions)
    async with sessions() as session:
        question = QuestionRecord(
            asker_id=asker, hub_id=hub_id, question="Where?", found=[], answer="There.", asked_at=datetime.now(UTC),
            total_ms=1, end=QuestionEnd.answered, kept_until=kept_until,
        )
        session.add(question)
        await session.commit()
        return question.id


async def _refused(sessions, account: str, statement: str) -> None:
    async with sessions_as(sessions, account)() as session:
        with pytest.raises(DBAPIError) as refusal:
            await session.execute(text(statement))
    assert "permission denied" in str(refusal.value), refusal.value


@pytest.mark.parametrize("account", ["api", "worker"])
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE question_records SET answer = 'changed'",
        "DELETE FROM question_records",
        "TRUNCATE question_records",
        "UPDATE security_events SET outcome = 'success'",
        "DELETE FROM security_events",
        "TRUNCATE security_events",
    ],
)
async def test_no_account_of_a_running_part_changes_or_removes_a_record(sessions, account, statement):
    """SR-13, tried under each account: refused by the database's grants, before any trigger is asked."""
    await _a_question_record(sessions, kept_until=datetime.now(UTC) - timedelta(days=1))
    await _refused(sessions, account, statement)


async def test_the_expirer_removes_only_records_whose_time_is_up(sessions):
    expired = await _a_question_record(sessions, kept_until=datetime.now(UTC) - timedelta(days=1))
    kept = await _a_question_record(sessions, kept_until=datetime.now(UTC) + timedelta(days=1))
    async with sessions_as(sessions, "expirer")() as session:
        removed = await session.execute(text("DELETE FROM question_records RETURNING id"))
        assert [row[0] for row in removed] == [expired]
        await session.commit()
    async with sessions() as session:
        assert list(await session.scalars(select(QuestionRecord.id))) == [kept]
    await _refused(sessions, "expirer", "UPDATE question_records SET answer = 'changed'")
    await _refused(sessions, "expirer", "SELECT * FROM pages")


async def test_the_apis_account_adds_a_security_event_whoever_asks_and_reads_none_unless_a_system_administrator(
    sessions,
):
    async with sessions_as(sessions, "api")() as session:
        await record(session, EventType.sign_in_failed, actor_email="nobody@example.com")
        await session.commit()
        assert (await session.execute(text("SELECT count(*) FROM security_events"))).scalar() == 0
    async with sessions() as session:
        administrator = User(email="admin@example.com", password_hash="x", full_name="Admin", role=GlobalRole.admin)
        session.add(administrator)
        await session.commit()
    async with sessions_as(sessions, "api")() as session:
        await act_for(session, administrator.id)
        assert (await session.execute(text("SELECT count(*) FROM security_events"))).scalar() == 1


async def _record_as(sessions, asker: uuid.UUID, **record) -> None:
    async with sessions_as(sessions, "api")() as session:
        await act_for(session, asker)
        session.add(
            QuestionRecord(
                question="Where?", found=[], answer="There.", asked_at=datetime.now(UTC), total_ms=1,
                end=QuestionEnd.answered, kept_until=datetime.now(UTC) + timedelta(days=1), **record,
            )
        )
        await session.commit()


async def test_a_question_record_is_added_only_as_its_askers_in_a_hub_of_theirs_or_of_their_chat_session(sessions):
    asker, someone = await _user(sessions), await _user(sessions, "someone@example.com")
    hub_id, other_hub = await add_hub(sessions), await add_hub(sessions, "Other")
    async with sessions() as session:
        chat = ChatSession(user_id=asker, hub_id=hub_id)
        theirs = ChatSession(user_id=someone, hub_id=hub_id)
        session.add_all([chat, theirs])
        await session.commit()
    # The asker is no member: a stopped answer is kept after its asker left the hub.
    await _record_as(sessions, asker, asker_id=asker, hub_id=hub_id, session_id=chat.id)
    for wrong in (
        dict(asker_id=someone, hub_id=hub_id, session_id=chat.id),
        dict(asker_id=asker, hub_id=other_hub, session_id=chat.id),
        dict(asker_id=asker, hub_id=hub_id, session_id=theirs.id),
        dict(asker_id=asker, hub_id=hub_id, session_id=None),
    ):
        with pytest.raises(DBAPIError, match="row-level security"):
            await _record_as(sessions, asker, **wrong)
    # A member's record stays possible once their chat session is gone (a failed answer).
    await _member(sessions, other_hub, asker)
    await _record_as(sessions, asker, asker_id=asker, hub_id=other_hub, session_id=uuid.uuid4())


async def test_a_chat_session_is_begun_only_in_a_hub_of_the_askers(sessions):
    asker, hub_id, other_hub = await _user(sessions), await add_hub(sessions), await add_hub(sessions, "Other")
    await _member(sessions, hub_id, asker)
    async with sessions_as(sessions, "api")() as session:
        await act_for(session, asker)
        session.add(ChatSession(user_id=asker, hub_id=hub_id))
        await session.commit()
        session.add(ChatSession(user_id=asker, hub_id=other_hub))
        with pytest.raises(DBAPIError, match="row-level security"):
            await session.commit()


@pytest.mark.parametrize("role, may", [(HubRole.viewer, False), (HubRole.editor, True), (HubRole.admin, True)])
async def test_a_hubs_content_is_changed_only_by_its_editors(sessions, role, may):
    user, hub_id = await _user(sessions), await add_hub(sessions)
    await _member(sessions, hub_id, user, role)
    page_id = await add_page(sessions, hub_id, "tea")
    async with sessions_as(sessions, "api")() as session:
        await act_for(session, user)
        changed = await session.execute(update(Page).where(Page.id == page_id).values(content="coffee"))
        assert changed.rowcount == (1 if may else 0)
        session.add(Page(hub_id=hub_id, title="New", content="New"))
        if may:
            await session.commit()
        else:
            with pytest.raises(DBAPIError, match="row-level security"):
                await session.commit()


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT content FROM page_versions",
        "SELECT title FROM pages",
        "SELECT filename FROM attachments",
        "SELECT answer FROM question_records",
        "SELECT question FROM question_records",
        "SELECT content FROM page_chunks",
        "SELECT title FROM chat_sessions",
    ],
)
async def test_upkeep_reads_no_text_of_a_hub(sessions, statement):
    async with sessions_as(sessions, "api")() as session:
        await session.execute(text("SET LOCAL ROLE wiki_upkeep"))
        with pytest.raises(DBAPIError) as refusal:
            await session.execute(text(statement))
    assert "permission denied" in str(refusal.value)


async def test_no_running_account_makes_a_temporary_table_to_stand_in_for_a_real_one(sessions):
    await _refused(sessions, "api", "CREATE TEMPORARY TABLE users (id uuid, role text, is_active boolean)")


async def test_every_table_is_under_row_level_security_with_a_rule_and_belongs_to_the_owner(sessions):
    """A new table never arrives without its rules (SR-04)."""
    async with sessions() as session:
        tables = {
            name: (owner, secured, rules)
            for name, owner, secured, rules in await session.execute(
                text(
                    "SELECT c.relname, pg_get_userbyid(c.relowner), c.relrowsecurity,"
                    " (SELECT count(*) FROM pg_policies p WHERE p.schemaname = 'public' AND p.tablename = c.relname)"
                    " FROM pg_class c WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r'"
                    " AND c.relname <> 'alembic_version'"
                )
            )
        }
    assert set(tables) == set(Base.metadata.tables)
    assert {name: values for name, values in tables.items() if values[:2] != ("wiki_owner", True) or not values[2]} == {}


async def test_no_running_account_is_a_superuser_passes_by_the_rules_or_owns_anything(sessions):
    async with sessions() as session:
        roles = {
            name: (superuser, bypass)
            for name, superuser, bypass in await session.execute(
                text("SELECT rolname, rolsuper, rolbypassrls FROM pg_roles WHERE rolname LIKE 'wiki\\_%'")
            )
        }
        owned = await session.scalar(
            text(
                "SELECT count(*) FROM pg_class WHERE relnamespace = 'public'::regnamespace"
                " AND pg_get_userbyid(relowner) <> 'wiki_owner'"
            )
        )
    assert set(roles) == {*ACCOUNTS.values(), "wiki_upkeep"}
    assert all(values == (False, False) for values in roles.values()), roles
    assert owned == 0


def _upkeep_callers() -> set[str]:
    callers = set()
    for path in COURSE_WORK.rglob("*.py"):
        module = ".".join(path.relative_to(COURSE_WORK.parent).with_suffix("").parts)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for function in ast.walk(tree):
            if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for node in ast.walk(function):
                called = node.func if isinstance(node, ast.Call) else None
                name = getattr(called, "id", None) or getattr(called, "attr", None)
                if name == "upkeep" and function.name != "upkeep":
                    callers.add(f"{module}:{function.name}")
    return callers


def test_only_the_named_acts_cross_hubs_as_upkeep():
    """Every switch to `wiki_upkeep` is one of the acts `course_work.database.UPKEEP_CALLERS` names, and each named act
    still makes it."""
    assert _upkeep_callers() == UPKEEP_CALLERS


async def test_the_wiki_refuses_to_start_on_an_account_its_rules_do_not_bind(sessions):
    for account in ("api", "worker", "expirer"):
        await refuse_an_unbound_account(sessions_as(sessions, account))
    with pytest.raises(UnboundAccount, match="wiki_owner"):
        await refuse_an_unbound_account(sessions)


async def test_a_chat_session_is_never_moved_to_another_hub_to_open_its_passages(sessions, leaky):
    also_theirs = leaky.every_hub[1]
    async with sessions_as(sessions, "api")() as session:
        await act_for(session, leaky.asker)
        await session.execute(update(ChatSession).where(ChatSession.id == leaky.chat).values(title="Renamed"))
        await session.commit()
    await _refused(sessions, "api", f"UPDATE chat_sessions SET hub_id = '{also_theirs}' WHERE id = '{leaky.chat}'")
    assert await _texts_as(sessions, "api", leaky.asker, chat_session=leaky.chat) == ["tea current"]


async def test_a_passage_counts_as_its_hubs_only_while_its_page_is_in_that_hub(sessions, leaky):
    theirs = leaky.every_hub[0]
    async with sessions() as session:
        # What a mistake of the worker, or a page moved between hubs, would leave: a passage naming the wrong hub.
        await session.execute(
            text("UPDATE page_chunks SET hub_id = :theirs WHERE content = 'tea of their other hub'"), {"theirs": theirs}
        )
        await session.commit()
    assert await _texts_as(sessions, "api", leaky.asker, chat_session=leaky.chat) == ["tea current"]
    assert await _texts_as(sessions, "api", leaky.asker, chat_session=leaky.chat_elsewhere) == []
