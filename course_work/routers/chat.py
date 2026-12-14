"""Chat router — Chatbot Interaction process."""

import json
import uuid
from collections.abc import AsyncIterator
from contextlib import aclosing
from datetime import UTC, datetime
from typing import Callable

from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse, StreamingResponse
from limits import parse as parse_limit
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from course_work.deps import (
    get_current_user,
    get_db,
    get_hub_access,
    get_model_giver,
    get_now,
    get_search_index,
    get_settings_for_tests,
)
from course_work.hub_access import HubAccess
from course_work.limits import Limit, refusal, utc_day
from course_work.models import ChatMessage, ChatMessageRole, ChatSession, HubMembership, User
from course_work.rate_limit import questions_limiter
from course_work.refused_access import AccessRefusal, Refused
from course_work.schemas import (
    ChatLimits,
    ChatMessageCreate,
    ChatMessagePublic,
    ChatSessionCreate,
    ChatSessionDetailPublic,
    ChatSessionPublic,
    ChatSessionRename,
    ChatStreamEvent,
)
from course_work.security_events import EventType, Outcome
from course_work.security_events import record as record_event
from course_work.services.ai.model_giver import ModelGiver
from course_work.services.ai_notice import ensure_acknowledged
from course_work.services.assistant_settings import ASSISTANT
from course_work.services.rag import answering
from course_work.services.rag.served_sources import mark_outdated_and_gone
from course_work.services.search_index import SearchIndex
from course_work.services.usage import tokens_today
from course_work.services.usage_limits import USAGE_LIMITS
from course_work.settings_for_tests import SettingsForTests

router = APIRouter(prefix="/chat", tags=["chat"])

# An answer arrives part by part: no cache keeps it, and no proxy in front (nginx) holds it back until it is whole.
_STREAM_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


async def _sse(events: AsyncIterator[answering.Event]) -> AsyncIterator[str]:
    """The answer's events as server-sent events. Closing it closes the answer, which then keeps its record."""
    async with aclosing(events):
        async for event in events:
            yield _sse_event(event)


def _sse_event(event: answering.Event) -> str:
    match event:
        case answering.Failed(note, label):
            # The note the asker gets no more of the answer with, and the model label as far as the question went.
            failed = {"type": "error", "content": note}
            if label is not None:
                failed["model"] = label.model_dump(mode="json")
            return f"data: {json.dumps(failed)}\n\n"
        case answering.Sentence(content, quote_numbers, quotes):
            sent = ChatStreamEvent(type="sentence", content=content, quote_numbers=quote_numbers, quotes=quotes)
        case answering.Removed(quotes):
            sent = ChatStreamEvent(type="removed", quotes=quotes)
        case answering.Unchecked(quotes):
            sent = ChatStreamEvent(type="unchecked", quotes=quotes)
        case answering.NotFound(content):
            sent = ChatStreamEvent(type="not_found", content=content)
        case answering.Done(message_id, grounded, label, cut):
            sent = ChatStreamEvent(type="done", message_id=message_id, grounded=grounded, model=label, cut=cut)
    return f"data: {sent.model_dump_json()}\n\n"


def _chat_sessions_of(user: User):
    """The user's chat sessions in the hubs they are a member of now.

    A chat session outlives its owner's membership but is out of reach without it,
    and comes back with it (docs/adr/0008).
    """
    return (
        select(ChatSession)
        .join(
            HubMembership,
            (HubMembership.hub_id == ChatSession.hub_id) & (HubMembership.user_id == ChatSession.user_id),
        )
        .where(ChatSession.user_id == user.id)
    )


async def _chat_session_or_404(db: AsyncSession, session_id: uuid.UUID, user: User, *options) -> ChatSession:
    session = await db.scalar(_chat_sessions_of(user).where(ChatSession.id == session_id).options(*options))
    if session is None:
        raise Refused(AccessRefusal.not_found, status.HTTP_404_NOT_FOUND, "Session not found")
    return session


@router.get("/sessions", response_model=list[ChatSessionPublic])
async def list_chat_sessions(
    hub_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await db.scalars(
        _chat_sessions_of(user).where(ChatSession.hub_id == hub_id).order_by(ChatSession.updated_at.desc())
    )
    return list(result)


@router.post("/sessions", response_model=ChatSessionPublic, status_code=status.HTTP_201_CREATED)
async def create_chat_session(
    payload: ChatSessionCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    hub_access: HubAccess = Depends(get_hub_access),
):
    await hub_access.ask(payload.hub_id)
    session = ChatSession(
        user_id=user.id,
        title=payload.title,
        hub_id=payload.hub_id,
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session


@router.get("/sessions/{session_id}", response_model=ChatSessionDetailPublic)
async def get_chat_session(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    chat_session = await _chat_session_or_404(db, session_id, user, selectinload(ChatSession.messages))
    detail = ChatSessionDetailPublic.model_validate(chat_session)
    # The sources of every answer stored before, and the quotes of every answer built from quotes, are marked in one
    # go, then given back in order.
    holders = [message for message in detail.messages if message.sources] + [
        part for message in detail.messages for part in message.parts or [] if part.quotes
    ]
    held = [list(h.sources if isinstance(h, ChatMessagePublic) else h.quotes) for h in holders]
    marked = await mark_outdated_and_gone(db, chat_session.hub_id, [s for each in held for s in each])
    start = 0
    for holder, each in zip(holders, held):
        end = start + len(each)
        if isinstance(holder, ChatMessagePublic):
            holder.sources = marked[start:end]
        else:
            holder.quotes = marked[start:end]
        start = end
    return detail


@router.patch("/sessions/{session_id}", response_model=ChatSessionPublic)
async def rename_chat_session(
    session_id: uuid.UUID,
    payload: ChatSessionRename,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """The owner's own, like deleting it: an archived hub does not stand in the way."""
    session = await _chat_session_or_404(db, session_id, user)
    session.title = payload.title
    # The list is ordered by updated_at; a new title is not a reason to move the session up in it.
    session.updated_at = ChatSession.updated_at
    await db.commit()
    await db.refresh(session)
    return session


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_chat_session(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    session = await _chat_session_or_404(db, session_id, user)
    await db.delete(session)
    await db.commit()
    return None


@router.get("/limits", response_model=ChatLimits)
async def read_chat_limits(
    _: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> ChatLimits:
    """The limits the question box keeps to, as a system administrator set them."""
    return ChatLimits(question_max_chars=(await ASSISTANT.get(db))["question_max_chars"])


async def _past_a_limit(db: AsyncSession, user: User, hub_id: uuid.UUID, question: str, now: datetime) -> JSONResponse | None:
    """The refusal of `question` by the first limit it is past, length, questions per minute, the person's tokens
    today, then the hub's, recorded as a `limit_refused` event of the person in the hub; None when it is past none,
    and then it counts towards the person's questions per minute."""
    longest = (await ASSISTANT.get(db))["question_max_chars"]
    usage = await USAGE_LIMITS.get(db)
    # The person's questions of the last 60 s, keyed by the person and not the address: people behind one address each
    # get theirs. A refused question is not counted. Kept by the limiter's clock.
    per_minute = parse_limit(f"{usage['questions_per_minute']}/minute")
    keys = (Limit.question_rate.value, str(user.id))
    # The daily limits open again at the next UTC midnight.
    next_day = utc_day(now)[1]
    if len(question) > longest:
        limit, given = Limit.question_length, {"longest": longest, "length": len(question)}
    elif not questions_limiter.test(per_minute, *keys):
        oldest_ends_at, _ = questions_limiter.get_window_stats(per_minute, *keys)
        retry_at = datetime.fromtimestamp(oldest_ends_at, UTC)
        limit, given = Limit.question_rate, {"retry_at": retry_at, "now": datetime.now(UTC), "questions": per_minute.amount}
    elif await tokens_today(db, now, asker_id=user.id) >= usage["user_daily_tokens"]:
        limit, given = Limit.user_daily_tokens, {"retry_at": next_day, "now": now}
    elif await tokens_today(db, now, hub_id=hub_id) >= usage["hub_daily_tokens"]:
        limit, given = Limit.hub_daily_tokens, {"retry_at": next_day, "now": now}
    else:
        questions_limiter.hit(per_minute, *keys)
        return None
    # A question too long gives its length, never its text.
    await record_event(
        db,
        EventType.limit_refused,
        actor=user,
        hub=hub_id,
        outcome=Outcome.refused,
        details={"limit": limit, "length": given.get("length")},
    )
    await db.commit()
    return refusal(limit, **given)


@router.post("/sessions/{session_id}/messages")
async def create_chat_message(
    session_id: uuid.UUID,
    payload: ChatMessageCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    search_index: SearchIndex = Depends(get_search_index),
    model_giver: ModelGiver = Depends(get_model_giver),
    hub_access: HubAccess = Depends(get_hub_access),
    now: Callable[[], datetime] = Depends(get_now),
    settings_for_tests: SettingsForTests = Depends(get_settings_for_tests),
):
    # Refused before anything is stored: the owner must be a member of the chat session's hub now.
    chat_session = await _chat_session_or_404(db, session_id, user)
    # Nor is anything searched: no passage of an archived hub is found for a new question (docs/adr/0002).
    await hub_access.ask(chat_session.hub_id)
    # Nor is a question taken from someone who was not told what the chat is: the API cannot go round the notice.
    await ensure_acknowledged(db, user.id)
    # Nor is a question past a limit searched or recorded, nor does it reach a model (SR-12).
    refused = await _past_a_limit(db, user, chat_session.hub_id, payload.content, now())
    if refused is not None:
        return refused

    # Save user message to Chat History DB
    user_msg = ChatMessage(
        session_id=chat_session.id,
        role=ChatMessageRole.user,
        content=payload.content,
    )
    db.add(user_msg)
    await db.commit()
    await db.refresh(user_msg)

    # Auto-title on first message if not set
    if not chat_session.title:
        chat_session.title = payload.content[:100]
        await db.commit()

    return StreamingResponse(
        _sse(
            answering.answer_question(
                db,
                chat_session,
                user_msg,
                search_index=search_index,
                model_giver=model_giver,
                hub_access=hub_access,
                asked_at=now(),
                datamarking=not settings_for_tests.datamarking_off,
            )
        ),
        media_type="text/event-stream",
        headers=_STREAM_HEADERS,
    )
