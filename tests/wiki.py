"""A small wiki for tests of the pages and attachments interfaces: one hub, one user, no HTTP.

The `wiki` fixture in tests/conftest.py builds it.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from course_work.hub_access import HubAccess
from course_work.models import Hub, User
from course_work.services.attachments import Attachments
from course_work.services.indexing import IndexingWorker
from course_work.services.pages import Pages
from course_work.services.search_index import SearchIndex
from tests.fakes import Clock, Deferred, FakeProviders, FakeStorageService


@dataclass
class Wiki:
    """One hub, one user, and the `Pages` and `Attachments` a request by that user would get."""

    pages: Pages
    attachments: Attachments
    author: User
    hub_id: uuid.UUID
    storage: FakeStorageService
    clock: Clock
    deferred: Deferred
    search_index: SearchIndex
    # The fake registry the search index's models come from.
    providers: FakeProviders
    # The indexing worker, over the same database and clock; `found` steps it.
    worker: IndexingWorker
    sessions: async_sessionmaker
    session: AsyncSession

    async def found(self, question: str) -> list[str]:
        """Run the deferred work and the worker, then return the passage texts a search finds in the hub."""
        await self.deferred.run()
        while await self.worker.step() is not None:
            pass
        passages = await self.search_index.search(question, [self.hub_id])
        return [passage.text for passage in passages]

    def hub_access(self, user: User) -> HubAccess:
        """Who may do what in a hub, as a request by `user` would ask it."""
        return HubAccess(self.session, self.pages, user, self.providers.model_giver)


async def add_hub(wiki: Wiki, name: str = "Other hub") -> uuid.UUID:
    async with wiki.sessions() as session:
        hub = Hub(name=name)
        session.add(hub)
        await session.commit()
        return hub.id


async def add_user(wiki: Wiki, email: str) -> User:
    async with wiki.sessions() as session:
        user = User(email=email, password_hash="x", full_name=email.split("@")[0])
        session.add(user)
        await session.commit()
        return user


def warnings_naming(caplog, text: str) -> list[str]:
    """The logged warnings that mention `text`."""
    return [
        record.getMessage()
        for record in caplog.records
        if record.levelname == "WARNING" and text in record.getMessage()
    ]
