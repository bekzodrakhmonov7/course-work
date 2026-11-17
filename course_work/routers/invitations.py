from fastapi import APIRouter, Depends, Request, status

from course_work.deps import get_invitations, require_admin
from course_work.models import Invitation, User
from course_work.rate_limit import limiter
from course_work.schemas import InvitationAccept, InvitationCreate, InvitationPublic, Token
from course_work.security import create_access_token
from course_work.services.invitations import Invitations

router = APIRouter(prefix="/invitations", tags=["invitations"])


@router.post("", response_model=InvitationPublic, status_code=status.HTTP_201_CREATED)
async def send_invitation(
    payload: InvitationCreate,
    invitations: Invitations = Depends(get_invitations),
    current_user: User = Depends(require_admin),
) -> Invitation:
    return await invitations.invite(email=payload.email, role=payload.role, sender=current_user)


@router.post("/accept", response_model=Token)
@limiter.limit("5/minute")
async def accept_invitation(
    request: Request,
    payload: InvitationAccept,
    invitations: Invitations = Depends(get_invitations),
) -> Token:
    """Open to whoever holds the token of the link. The answer is a session, as sign-in gives."""
    user = await invitations.accept(
        token=payload.token, full_name=payload.full_name, password=payload.password
    )
    return Token(access_token=create_access_token(user.id))
