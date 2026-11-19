"""The "needs attention" list of a hub, for its hub administrators (`course_work.services.needs_attention`)."""

from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.archived_hubs import require_changeable
from course_work.deps import get_current_user, get_db, get_hub_or_404, get_now, require_hub_role
from course_work.models import HubRole, User
from course_work.schemas import HeldVersionRejection, NeedsAttentionEntry
from course_work.services.needs_attention import (
    Entry,
    NotOnTheList,
    Overtaken,
    approve,
    needs_attention,
    reject,
    take_off_the_list,
)

router = APIRouter(prefix="/hubs/{hub_id}/needs-attention", tags=["needs attention"])


@router.get("", response_model=list[NeedsAttentionEntry])
async def list_needs_attention(
    hub_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Entry]:
    """The hub's failed and held versions that are the newest of their page or attachment, newest saved first;
    archived hub or not."""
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
    await _require_to_decide(session, hub_id, current_user)
    try:
        await take_off_the_list(session, hub_id, version_id)
    except NotOnTheList as refused:
        raise _not_on_the_list() from refused


@router.post("/{version_id}/approve", status_code=status.HTTP_204_NO_CONTENT)
async def approve_held_version(
    hub_id: UUID,
    version_id: UUID,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    now: Callable[[], datetime] = Depends(get_now),
) -> None:
    """Approve a held version as a whole, the hub administrator's own included: it becomes current once the worker
    has run, and its fragments hold no later version of its page or attachment. Refused with 409 once a newer save
    overtook it, and in an archived hub, as every change is."""
    await _require_to_decide(session, hub_id, current_user)
    try:
        await approve(session, hub_id, version_id, by=current_user, now=now())
    except Overtaken as refused:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A newer version has been saved since. Only the newest version can be approved.",
        ) from refused
    except NotOnTheList as refused:
        raise _not_on_the_list() from refused


@router.post("/{version_id}/reject", status_code=status.HTTP_204_NO_CONTENT)
async def reject_held_version(
    hub_id: UUID,
    version_id: UUID,
    payload: HeldVersionRejection,
    session: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
    now: Callable[[], datetime] = Depends(get_now),
) -> None:
    """Reject a held version as a whole, with a short note to its editor if the hub administrator wishes: it never
    becomes current. Refused in an archived hub, as every change is."""
    await _require_to_decide(session, hub_id, current_user)
    try:
        await reject(session, hub_id, version_id, payload.note, by=current_user, now=now())
    except NotOnTheList as refused:
        raise _not_on_the_list() from refused


async def _require_to_decide(session: AsyncSession, hub_id: UUID, user: User) -> None:
    """Require a hub administrator of the hub, in a hub that can be changed."""
    hub = await get_hub_or_404(session, hub_id)
    await require_hub_role(session, hub_id, user, {HubRole.admin})
    require_changeable(hub)


def _not_on_the_list() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="This version is not on the list.")
