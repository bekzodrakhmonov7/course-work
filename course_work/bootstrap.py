from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.audit import add_audit_log
from course_work.models import Hub, HubMembership, HubRole, Page, PageVersion, User


async def bootstrap_starter_hub(session: AsyncSession, user: User) -> None:
    """Creates a default starter hub and a welcoming page for the first user."""
    # Safety check: see if starter hub already exists
    existing_hub = await session.scalar(
        select(Hub).where(Hub.name == "Starter Hub")
    )
    if existing_hub is not None:
        return

    # 1. Create Starter Hub
    hub = Hub(
        name="Starter Hub",
        description="This is the default starter hub populated with an introductory guide.",
    )
    session.add(hub)
    await session.flush()

    # 2. Assign the user as administrator of the Starter Hub
    membership = HubMembership(
        hub_id=hub.id,
        user_id=user.id,
        role=HubRole.admin,
        assigned_by_id=user.id,
    )
    session.add(membership)

    # 3. Create the starter page
    page = Page(
        hub_id=hub.id,
        parent_id=None,
        title="Getting Started",
        content=(
            "Welcome to the Wiki System!\n\n"
            "This starter page has been automatically generated to help you get familiar "
            "with the environment.\n\n"
            "Lorem ipsum dolor sit amet, consectetur adipiscing elit. Sed do eiusmod "
            "tempor incididunt ut labore et dolore magna aliqua. Ut enim ad minim veniam, "
            "quis nostrud exercitation ullamco laboris nisi ut aliquip ex ea commodo "
            "consequat. Duis aute irure dolor in reprehenderit in voluptate velit esse "
            "cillum dolore eu fugiat nulla pariatur. Excepteur sint occaecat cupidatat "
            "non proident, sunt in culpa qui officia deserunt mollit anim id est laborum."
        ),
        properties={"tags": ["welcome", "starter"]},
        created_by_id=user.id,
        updated_by_id=user.id,
    )
    session.add(page)
    await session.flush()

    # 4. Create initial version of starter page
    version = PageVersion(
        page_id=page.id,
        version_number=1,
        title=page.title,
        content=page.content,
        properties=page.properties,
        created_by_id=user.id,
    )
    session.add(version)

    # 5. Create audit logs
    add_audit_log(
        session,
        action="hub.created",
        actor_user_id=user.id,
        hub_id=hub.id,
    )
    add_audit_log(
        session,
        action="hub.member_assigned",
        actor_user_id=user.id,
        hub_id=hub.id,
        metadata={"user_id": str(user.id), "role": HubRole.admin.value},
    )
    add_audit_log(
        session,
        action="page.created",
        actor_user_id=user.id,
        hub_id=hub.id,
        page_id=page.id,
    )
