import uuid

from sqlalchemy import select

from course_work.models import Hub, Page, PageVersion


async def add_hub(sessions, name: str = "Hub") -> uuid.UUID:
    async with sessions() as session:
        hub = Hub(name=name)
        session.add(hub)
        await session.commit()
        return hub.id


async def add_page(sessions, hub_id: uuid.UUID, content: str, title: str = "Page") -> uuid.UUID:
    """A page with one version, which is current, as the migration leaves a page; no passages are made yet."""
    async with sessions() as session:
        page = Page(hub_id=hub_id, title=title, content=content)
        session.add(page)
        await session.flush()
        version = PageVersion(
            page_id=page.id, version_number=1, title=title, content=content, is_latest=True, has_been_current=True
        )
        session.add(version)
        await session.flush()
        page.current_version_id = version.id
        await session.commit()
        return page.id


async def newest_page_version(sessions, page_id: uuid.UUID) -> uuid.UUID:
    async with sessions() as session:
        return await session.scalar(
            select(PageVersion.id)
            .where(PageVersion.page_id == page_id)
            .order_by(PageVersion.version_number.desc())
            .limit(1)
        )


async def index_page(index, sessions, page_id: uuid.UUID):
    """Make the page's newest version current, as the worker does; the outcome."""
    return await index.make_current(await newest_page_version(sessions, page_id))
