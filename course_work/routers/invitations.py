from fastapi import APIRouter, Depends, status

from course_work.deps import get_invitations, require_admin
from course_work.models import Invitation, User
from course_work.schemas import InvitationCreate, InvitationPublic
from course_work.services.invitations import Invitations

router = APIRouter(prefix="/invitations", tags=["invitations"])


@router.post("", response_model=InvitationPublic, status_code=status.HTTP_201_CREATED)
async def send_invitation(
    payload: InvitationCreate,
    invitations: Invitations = Depends(get_invitations),
    current_user: User = Depends(require_admin),
) -> Invitation:
    return await invitations.invite(email=payload.email, role=payload.role, sender=current_user)
