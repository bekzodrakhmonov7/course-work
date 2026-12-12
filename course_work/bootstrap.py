from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import Hub, HubMembership, HubRole, Page, User
from course_work.services.ai.factory import Use
from course_work.services.ai import registry
from course_work.services.ai.model_giver import NoModelRegistered, default_choice
from course_work.services.pages import Pages

STARTER_PAGE_TITLE = "Getting Started"
STARTER_PAGE_CONTENT = (
    "<p>Welcome to the Wiki System!</p>"
    "<p>This starter page has been automatically generated to help you get familiar "
    "with the environment.</p>"
    "<p>Lorem ipsum dolor sit amet, consectetur adipiscing elit. Sed do eiusmod "
    "tempor incididunt ut labore et dolore magna aliqua. Ut enim ad minim veniam, "
    "quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo "
    "consequat. Duis aute irure dolor in reprehenderit in voluptate velit esse "
    "cillum dolore eu fugiat nulla pariatur. Excepteur sint occaecat cupidatat "
    "non proident, sunt in culpa qui officia deserunt mollit anim id est laborum.</p>"
)


async def bootstrap_starter_hub(session: AsyncSession, user: User, pages: Pages) -> Page | None:
    """Create the starter hub with its welcoming page for the first system administrator.

    Returns the starter page, or None if the starter hub already exists.
    Creating the page commits `session`, so the hub, the membership and
    anything else pending in it (the new user) are stored in the same transaction.
    """
    existing_hub = await session.scalar(select(Hub).where(Hub.name == "Starter Hub"))
    if existing_hub is not None:
        return None

    # "Local only", indexed by the installation's default embedding model, named as every hub's is (docs/adr/0017).
    # With no model registered yet, it follows the default embedding model registered later.
    try:
        embedding = default_choice(await registry.read(session), Use.embedding)
    except NoModelRegistered:
        embedding = None
    hub = Hub(
        name="Starter Hub",
        description="This is the default starter hub populated with an introductory guide.",
        embedding_provider=embedding and embedding.provider,
        embedding_model=embedding and embedding.name,
    )
    session.add(hub)
    await session.flush()
    session.add(HubMembership(hub_id=hub.id, user_id=user.id, role=HubRole.admin))
    # Before the page: the database admits a hub's pages only to its members (SR-04).
    await session.flush()

    return await pages.create(hub.id, user, STARTER_PAGE_TITLE, STARTER_PAGE_CONTENT)
