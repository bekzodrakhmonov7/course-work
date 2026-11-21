"""The AI notice: read it, and acknowledge it before the first question (GLOSSARY "AI notice")."""

from dataclasses import asdict
from datetime import datetime
from typing import Callable

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.deps import get_current_user, get_db, get_now
from course_work.models import AiNoticeAcknowledgment, User
from course_work.schemas import AiNoticeAcknowledgmentCreate, AiNoticeAcknowledgmentPublic, AiNoticePublic
from course_work.services.ai_notice import acknowledge, current_notice, has_acknowledged

router = APIRouter(prefix="/ai-notice", tags=["ai notice"])


@router.get("", response_model=AiNoticePublic)
async def read_ai_notice(
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
) -> AiNoticePublic:
    """The notice as it is now, the same for everyone, and whether the caller has acknowledged it."""
    notice = await current_notice(session)
    return AiNoticePublic(**asdict(notice), acknowledged=await has_acknowledged(session, user.id))


@router.post("/acknowledgments", response_model=AiNoticeAcknowledgmentPublic, status_code=status.HTTP_201_CREATED)
async def acknowledge_ai_notice(
    payload: AiNoticeAcknowledgmentCreate,
    user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    now: Callable[[], datetime] = Depends(get_now),
) -> AiNoticeAcknowledgment:
    """"I understand" of the notice the caller was shown, which must be the notice as it is now: one for every hub and
    chat session. A notice changed since is refused, 409 `ai_notice_changed`, and nothing recorded."""
    return await acknowledge(session, user.id, now(), version=payload.version, kept_days=payload.kept_days)
