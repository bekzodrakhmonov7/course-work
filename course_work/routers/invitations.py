import uuid

from fastapi import APIRouter, Depends, Request, status

from course_work.deps import get_invitations, get_two_step_sign_in, require_admin
from course_work.models import Invitation, User
from course_work.rate_limit import limiter
from course_work.schemas import InvitationAccept, InvitationCreate, InvitationListed, InvitationPublic, Token
from course_work.security import create_access_token
from course_work.services.invitations import Invitations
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


@router.post("/accept", response_model=Token)
@limiter.limit("5/minute")
async def accept_invitation(
    request: Request,
    payload: InvitationAccept,
    invitations: Invitations = Depends(get_invitations),
    two_step_sign_in: TwoStepSignIn = Depends(get_two_step_sign_in),
) -> Token:
    """Open to whoever holds the token of the link. The answer is a session, as sign-in gives.

    While two-step sign-in is required it is a set-up session: the new user has no authenticator yet.
    """
    user = await invitations.accept(
        token=payload.token, full_name=payload.full_name, password=payload.password
    )
    for_set_up_only = await two_step_sign_in.set_up_is_due(user)
    return Token(access_token=create_access_token(user.id, for_set_up_only=for_set_up_only))
