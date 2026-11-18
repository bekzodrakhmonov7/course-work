"""Admin router — admin-only operations."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import get_db, get_hub_or_404, get_search_index, get_two_step_sign_in, require_admin
from course_work.hub_administrators import (
    active_hub_administrator_exists,
    get_user_to_name_hub_administrator,
    give_hub_role,
    has_active_hub_administrator,
)
from course_work.models import Hub, HubMembership, HubRole, User
from course_work.rate_limit import limiter
from course_work.schemas import (
    HubAdministratorNomination,
    HubDirectoryEntry,
    HubMembershipPublic,
    ReindexResponse,
    ReindexResult,
    TwoStepSignInSettings,
)
from course_work.services.search_index import SearchIndex
from course_work.services.two_step_sign_in import TwoStepSignIn

router = APIRouter(tags=["admin"])


@router.post("/admin/reindex", response_model=ReindexResponse)
@limiter.limit("1/10minute")
async def admin_reindex(
    request: Request,
    _: User = Depends(require_admin),
    search_index: SearchIndex = Depends(get_search_index),
) -> ReindexResponse:
    """Reindex all page content + attachments with the current embedding model."""
    pages = await search_index.rebuild()
    failed = sum(1 for page in pages if not page.ok)
    return ReindexResponse(
        total_pages=len(pages),
        reindexed=len(pages) - failed,
        failed=failed,
        results=[
            ReindexResult(page_id=page.page_id, status="ok", chunks=page.passages)
            if page.ok
            else ReindexResult(page_id=page.page_id, status="error", error=page.error)
            for page in pages
        ],
    )


@router.get("/admin/hubs", response_model=list[HubDirectoryEntry])
async def hub_directory(
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> list[HubDirectoryEntry]:
    """The hub directory: every hub, with nothing of its content and nothing of who its members are."""
    rows = await session.execute(
        select(Hub.id, Hub.name, Hub.description, active_hub_administrator_exists(Hub.id)).order_by(
            Hub.name, Hub.id
        )
    )
    return [
        HubDirectoryEntry(
            id=hub_id, name=name, description=description, has_active_hub_administrator=has_administrator
        )
        for hub_id, name, description, has_administrator in rows
    ]


@router.post("/admin/hubs/{hub_id}/hub-administrator", response_model=HubMembershipPublic)
async def name_hub_administrator(
    hub_id: UUID,
    payload: HubAdministratorNomination,
    _: User = Depends(require_admin),
    session: AsyncSession = Depends(get_db),
) -> HubMembership:
    """Name a hub administrator for a hub that has no active one.

    The only way the global role reaches into a hub (ADR 0008).
    """
    await get_hub_or_404(session, hub_id)
    if await has_active_hub_administrator(session, hub_id):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This hub already has an active hub administrator. Hub roles in it are given by its hub administrators.",
        )
    user = await get_user_to_name_hub_administrator(session, payload.user_id)
    return await give_hub_role(session, hub_id, user.id, HubRole.admin)


@router.get("/admin/two-step-sign-in", response_model=TwoStepSignInSettings)
async def read_two_step_sign_in_settings(
    _: User = Depends(require_admin),
    two_step_sign_in: TwoStepSignIn = Depends(get_two_step_sign_in),
) -> TwoStepSignInSettings:
    """The wiki-wide settings of two-step sign-in."""
    return TwoStepSignInSettings(requirement=await two_step_sign_in.requirement())


@router.put("/admin/two-step-sign-in", response_model=TwoStepSignInSettings)
async def change_two_step_sign_in_settings(
    payload: TwoStepSignInSettings,
    current_user: User = Depends(require_admin),
    two_step_sign_in: TwoStepSignIn = Depends(get_two_step_sign_in),
) -> TwoStepSignInSettings:
    """Sets the two-step sign-in requirement for every user. Sessions already open keep working.

    `required` is refused unless the system administrator has an authenticator
    of their own, so that they are not the first person the rule stops.
    """
    await two_step_sign_in.set_requirement(payload.requirement, by=current_user)
    return TwoStepSignInSettings(requirement=await two_step_sign_in.requirement())
