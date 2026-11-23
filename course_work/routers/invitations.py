import uuid

from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import get_db, get_invitations, get_sessions, get_two_step_sign_in, require_admin
from course_work.models import Invitation, User
from course_work.rate_limit import limiter
from course_work.routers.auth import open_session
from course_work.schemas import InvitationAccept, InvitationCreate, InvitationListed, InvitationPublic, SessionOpened
from course_work.services.invitations import Invitations
from course_work.services.sessions import Sessions
from course_work.services.two_step_sign_in import TwoStepSignIn

router = APIRouter(prefix="/invitations", tags=["invitations"])


@router.post("", response_model=InvitationPublic, status_code=status.HTTP_201_CREATED)
async def send_invitation(
    payload: InvitationCreate,
    invitations: Invitations = Depends(get_invitations),
    current_user: User = Depends(require_admin),
) -> Invitation:
    return await invitations.invite(email=payload.email, role=payload.role, sender=current_user)


@router.get("", response_model=list[InvitationListed])
async def list_invitations(
    invitations: Invitations = Depends(get_invitations),
    current_user: User = Depends(require_admin),
) -> list[InvitationListed]:
    """The invitations that still need attention: the pending ones, expired or not."""
    return [
        InvitationListed(
            **InvitationPublic.model_validate(invitation).model_dump(),
            expired=invitations.is_expired(invitation),
            invited_by=invitation.invited_by,
        )
        for invitation in await invitations.listed()
    ]


@router.post("/{invitation_id}/resend", response_model=InvitationPublic)
async def resend_invitation(
    invitation_id: uuid.UUID,
    invitations: Invitations = Depends(get_invitations),
    current_user: User = Depends(require_admin),
) -> Invitation:
    """Emails a new link; the one sent before stops working and its lifetime starts anew."""
    return await invitations.resend(invitation_id, sender=current_user)


@router.delete("/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invitation(
    invitation_id: uuid.UUID,
    invitations: Invitations = Depends(get_invitations),
    current_user: User = Depends(require_admin),
) -> None:
    await invitations.revoke(invitation_id, by=current_user)


@router.post("/accept", response_model=SessionOpened)
@limiter.limit("5/minute")
async def accept_invitation(
    request: Request,
    response: Response,
    payload: InvitationAccept,
    invitations: Invitations = Depends(get_invitations),
    two_step_sign_in: TwoStepSignIn = Depends(get_two_step_sign_in),
    session: AsyncSession = Depends(get_db),
    sessions: Sessions = Depends(get_sessions),
) -> SessionOpened:
    """Open to whoever holds the token of the link. The answer is a session, in a cookie, as sign-in gives.

    While two-step sign-in is required it is a set-up session: the new user has no authenticator yet.
    """
    user = await invitations.accept(
        token=payload.token, full_name=payload.full_name, password=payload.password
    )
    for_set_up_only = await two_step_sign_in.set_up_is_due(user)
    await open_session(request, response, session, sessions, user, for_set_up_only=for_set_up_only)
    return SessionOpened(set_up_due=for_set_up_only)
