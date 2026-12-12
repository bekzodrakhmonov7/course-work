"""The command that creates the first system administrator, run with the operator's answers typed for them."""

import asyncio
import getpass
import inspect

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from course_work.deps import get_db, get_now, get_search_index, get_storage
from course_work.first_system_administrator import Refused, create_first_system_administrator, main
from course_work.main import create_app
from course_work.services.ai.model_giver import ModelGiver
from course_work.models import Hub, User
from course_work.services.indexing import IndexingWorker
from tests.api import OWN_ORIGIN, auth_header, session_token_in
from tests.fakes import FakeStorageService, make_search_index

PASSWORD = "river-stone-lantern"


class Terminal:
    """Stands in for the operator: answers each prompt, and records what was asked and how.

    `answers` are given in the order asked: email address, name, password, password again.
    The password answers are given only to prompts that do not echo.
    """

    def __init__(self, email="Olga.Root@Example.com", name="Olga Root", password=PASSWORD, repeated=None):
        self._echoed = [email, name]
        self._hidden = [password, password if repeated is None else repeated]
        self.echoed_prompts: list[str] = []
        self.hidden_prompts: list[str] = []

    def ask(self, prompt: str) -> str:
        self.echoed_prompts.append(prompt)
        return self._echoed.pop(0)

    def ask_secret(self, prompt: str) -> str:
        self.hidden_prompts.append(prompt)
        return self._hidden.pop(0)


@pytest.fixture
def storage():
    return FakeStorageService()


@pytest.fixture
def search_index(sessions, storage):
    return make_search_index(sessions, storage=storage)


@pytest.fixture
def run_command(sessions, storage):
    """Run the command against the test database with this terminal."""

    async def run(terminal: Terminal) -> User:
        return await create_first_system_administrator(
            sessions,
            storage=storage,
            ask=terminal.ask,
            ask_secret=terminal.ask_secret,
        )

    return run


@pytest.fixture
async def client(sessions, search_index, storage):
    async def override_get_db():
        async with sessions() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_search_index] = lambda: search_index
    app.dependency_overrides[get_storage] = lambda: storage
    # The registry of the test's database.
    app.state.model_giver = ModelGiver(sessions)
    app.state.sessions = sessions
    app.state.limiter.reset()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=OWN_ORIGIN) as test_client:
        yield test_client


async def sign_in(client: AsyncClient, email: str, password: str = PASSWORD):
    return await client.post("/auth/token", data={"username": email, "password": password})


async def count(sessions, model) -> int:
    async with sessions() as session:
        return await session.scalar(select(func.count()).select_from(model))


async def test_two_runs_at_the_same_moment_create_one_user(run_command, sessions):
    outcomes = await asyncio.gather(
        run_command(Terminal(email="olga.root@example.com")),
        run_command(Terminal(email="pavel.root@example.com")),
        return_exceptions=True,
    )

    assert sorted(type(outcome).__name__ for outcome in outcomes) == ["Refused", "User"]
    assert await count(sessions, User) == 1
    assert await count(sessions, Hub) == 1


async def test_on_an_empty_database_the_command_creates_a_system_administrator_who_can_sign_in(
    run_command, client: AsyncClient
):
    await run_command(Terminal(email="olga.root@example.com", name="Olga Root"))

    response = await sign_in(client, "olga.root@example.com")
    assert response.status_code == 200, response.text
    token = session_token_in(response)
    me = (await client.get("/auth/me", headers=auth_header(token))).json()
    assert me["email"] == "olga.root@example.com"
    assert me["full_name"] == "Olga Root"
    assert me["role"] == "admin"
    assert me["is_active"] is True


async def test_the_first_system_administrator_has_the_starter_hub(run_command, client: AsyncClient):
    user = await run_command(Terminal(email="olga.root@example.com"))

    token = session_token_in(await sign_in(client, "olga.root@example.com"))
    headers = auth_header(token)
    hubs = (await client.get("/hubs", headers=headers)).json()
    assert [hub["name"] for hub in hubs] == ["Starter Hub"]
    hub_id = hubs[0]["id"]
    members = (await client.get(f"/hubs/{hub_id}/members", headers=headers)).json()
    assert [(member["user_id"], member["role"]) for member in members] == [(str(user.id), "admin")]
    pages = (await client.get(f"/hubs/{hub_id}/pages", headers=headers)).json()
    assert [page["title"] for page in pages] == ["Getting Started"]


async def test_the_starter_hub_is_local_only_and_names_the_installations_default_embedding_model(
    run_command, sessions
):
    """The installation's default embedding model is the one tests/providers.toml registers: "fake-embedding" of
    "local". It is stored by name, as every hub's is (docs/adr/0017)."""
    await run_command(Terminal(email="olga.root@example.com"))

    async with sessions() as session:
        stored = (
            await session.execute(select(Hub.model_policy, Hub.embedding_provider, Hub.embedding_model))
        ).one()

    assert (stored[0].value, stored[1], stored[2]) == ("local_only", "local", "fake-embedding")


async def test_the_starter_page_is_in_the_search_index_once_the_indexing_worker_has_run(
    run_command, sessions, search_index
):
    await run_command(Terminal())
    worker = IndexingWorker(session_factory=sessions, search_index=search_index, now=get_now())
    while await worker.step() is not None:
        pass

    async with sessions() as session:
        hub_ids = list(await session.scalars(select(Hub.id)))
    found = await search_index.search("Welcome to the Wiki System!", hub_ids)
    assert found, "the starter page has no passages in the search index"


@pytest.mark.parametrize("is_active", [True, False], ids=["active", "deactivated"])
async def test_with_any_user_present_the_command_refuses_and_changes_nothing(
    run_command, sessions, is_active
):
    async with sessions() as session:
        session.add(User(email="someone@example.com", password_hash="x", is_active=is_active))
        await session.commit()
    terminal = Terminal()

    with pytest.raises(Refused, match="A user already exists"):
        await run_command(terminal)

    assert terminal.echoed_prompts == [] and terminal.hidden_prompts == []
    assert await count(sessions, User) == 1
    assert await count(sessions, Hub) == 0


@pytest.mark.parametrize(
    "password, reason",
    [
        ("kvkvkvkvkvk", "The password must be at least 12 characters long"),
        ("kv" * 64 + "k", "The password must be at most 128 characters long"),
        ("QwertyUiop123", "The password is on the list of unsafe passwords"),
        ("river-OLGA.root-stone", "The password must not contain your email address"),
        ("river-the-ROOT-stone", "The password must not contain your name"),
    ],
)
async def test_a_password_that_fails_the_password_rule_is_refused_with_the_reason_and_nothing_is_created(
    run_command, sessions, password, reason
):
    terminal = Terminal(email="olga@example.com", name="Olga Root", password=password)

    with pytest.raises(Refused) as refusal:
        await run_command(terminal)

    assert str(refusal.value) == reason
    assert await count(sessions, User) == 0
    assert await count(sessions, Hub) == 0


async def test_two_password_entries_that_differ_are_refused(run_command, sessions):
    terminal = Terminal(password=PASSWORD, repeated=PASSWORD + "x")

    with pytest.raises(Refused, match="The two password entries differ"):
        await run_command(terminal)

    assert await count(sessions, User) == 0
    assert await count(sessions, Hub) == 0


async def test_the_password_is_asked_for_twice_and_only_without_echo(run_command):
    terminal = Terminal()

    await run_command(terminal)

    # `Terminal` answers with the password only where nothing is echoed.
    assert terminal.hidden_prompts == ["Password: ", "Password again: "]
    assert terminal.echoed_prompts == ["Email address: ", "Name: "]


def test_in_a_real_terminal_the_password_is_read_by_getpass():
    defaults = inspect.signature(create_first_system_administrator).parameters

    assert defaults["ask_secret"].default is getpass.getpass
    assert defaults["ask"].default is input


@pytest.mark.parametrize("argv", [["--password", PASSWORD], ["--password=" + PASSWORD], [PASSWORD]])
def test_the_password_cannot_be_passed_as_a_command_line_argument(argv, capsys):
    with pytest.raises(SystemExit) as exit_:
        main(argv)

    assert exit_.value.code == 2
    assert "unrecognized arguments" in capsys.readouterr().err


async def test_the_email_address_is_stored_lowercased(run_command, client: AsyncClient):
    user = await run_command(Terminal(email="  Olga.Root@Example.COM "))

    assert user.email == "olga.root@example.com"
    token = session_token_in(await sign_in(client, "olga.root@example.com"))
    me = (await client.get("/auth/me", headers=auth_header(token))).json()
    assert me["email"] == "olga.root@example.com"


@pytest.mark.parametrize(
    "answers, reason",
    [
        ({"email": "not an address"}, "That is not an email address"),
        ({"name": "   "}, "A name is required"),
        ({"name": "n" * 201}, "The name must be at most 200 characters long"),
    ],
)
async def test_an_email_address_or_name_that_cannot_be_stored_is_refused(
    run_command, sessions, answers, reason
):
    with pytest.raises(Refused, match=reason):
        await run_command(Terminal(**answers))

    assert await count(sessions, User) == 0
