"""The "needs attention" list of a hub, for its hub administrators (`course_work.services.needs_attention`)."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.archived_hubs import require_changeable
from course_work.deps import get_current_user, get_db, get_hub_or_404, require_hub_role
from course_work.models import HubRole, User
from course_work.schemas import NeedsAttentionEntry
from course_work.services.needs_attention import Entry, NotOnTheList, needs_attention, take_off_the_list

router = APIRouter(prefix="/hubs/{hub_id}/needs-attention", tags=["needs attention"])


@router.get("", response_model=list[NeedsAttentionEntry])
async def list_needs_attention(
    hub_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Entry]:
    """The hub's failed versions that are the newest of their page or attachment, newest saved first; archived hub
    or not."""
    await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, current_user, {HubRole.admin})
    return await needs_attention(session, hub_id)


@router.delete("/{version_id}", status_code=status.HTTP_204_NO_CONTENT)
async def take_version_off_the_list(
    hub_id: UUID,
    version_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    """Take a failed version off the list; its index status stays failed. Refused in an archived hub, as every
    change is."""
    hub = await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, current_user, {HubRole.admin})
    require_changeable(hub)
    try:
        await take_off_the_list(session, hub_id, version_id)
    except NotOnTheList as refused:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This version is not on the list.") from refused
