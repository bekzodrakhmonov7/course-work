"""Chat router — Chatbot Interaction process."""

import json
import logging
import uuid
from typing import AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from course_work.deps import get_current_user, get_db, get_hub_access, get_model_policy, get_search_index
from course_work.hub_access import HubAccess, HubAccessRefused, HubUnderMaintenance
from course_work.models import ChatMessage, ChatMessageRole, ChatSession, HubMembership, User
from course_work.schemas import (
    ChatMessageCreate,
    ChatMessagePublic,
    ChatSessionCreate,
    ChatSessionDetailPublic,
    ChatSessionPublic,
    ChatSessionRename,
    ChatStreamEvent,
)
from course_work.services.ai.factory import Use
from course_work.services.ai.model_policy import ModelPolicy
from course_work.services.rag.ai_retrieval import NO_RESULTS_MESSAGE, retrieve_context, stream_answer
from course_work.services.search_index import SearchIndex

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])


def _stopped(refusal: HubAccessRefused) -> str:
    """The note that ends an answer stopped while it was arriving: its asker was removed from the hub or the hub
    archived, or the hub went under maintenance."""
    note = str(refusal) if isinstance(refusal, HubUnderMaintenance) else "You no longer have access to this hub"
    return f"data: {json.dumps({'type': 'error', 'content': note})}\n\n"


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
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    return session


async def _stream_chat_response(
    search_index: SearchIndex,
    model_policy: ModelPolicy,
    session: AsyncSession,
    hub_access: HubAccess,
    chat_session: ChatSession,
    user_message: ChatMessage,
) -> AsyncGenerator[str, None]:
    # Flow: load history → retrieve context → stream LLM answer (or canned no-results)
    # Whether the answer may go on is asked before each part of it is sent or kept.
    hub_id = chat_session.hub_id

    try:
        result = await session.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == chat_session.id)
            .order_by(ChatMessage.created_at.asc())
        )
        history = list(result)

        passages, sources = await retrieve_context(
            search_index=search_index,
            session=session,
            query=user_message.content,
            hub_id=chat_session.hub_id,
        )

        if stopped := await hub_access.answer_stopped_by(hub_id):
            yield _stopped(stopped)
            return
        yield f"data: {json.dumps({'type': 'sources','sources': [s.model_dump(mode='json') for s in sources]})}\n\n"

        if not passages:
            full_response = NO_RESULTS_MESSAGE
            event = ChatStreamEvent(type="token", content=full_response)
            yield f"data: {event.model_dump_json()}\n\n"

            assistant_msg = ChatMessage(
                session_id=chat_session.id,
                role=ChatMessageRole.assistant,
                content=full_response,
                sources=[],
            )
            session.add(assistant_msg)
            await session.commit()
            await session.refresh(assistant_msg)

            event = ChatStreamEvent(type="done", message_id=assistant_msg.id)
            yield f"data: {event.model_dump_json()}\n\n"
            return

        full_response = ""
        try:
            # Asked immediately before the request; a model that is not given or fails is never replaced by another.
            answering = await model_policy.model(hub_id, Use.answering)
            async for token in stream_answer(answering.model, passages, history):
                if stopped := await hub_access.answer_stopped_by(hub_id):
                    yield _stopped(stopped)
                    return
                full_response += token
                event = ChatStreamEvent(type="token", content=token)
                yield f"data: {event.model_dump_json()}\n\n"
        except Exception as exc:
            # The type only: a provider's message may quote what it was sent.
            logger.warning("The answering model failed: %s", type(exc).__name__)
            yield f"data: {json.dumps({'type': 'error', 'content': 'The AI provider returned an error. Please try again.'})}\n\n"
            return

        # The unfinished answer of someone removed meanwhile, or of a hub archived or under maintenance meanwhile, is
        # not kept.
        if stopped := await hub_access.answer_stopped_by(hub_id):
            yield _stopped(stopped)
            return
        assistant_msg = ChatMessage(
            session_id=chat_session.id,
            role=ChatMessageRole.assistant,
            content=full_response,
            sources=[s.model_dump(mode="json") for s in sources],
        )
        session.add(assistant_msg)
        await session.commit()
        await session.refresh(assistant_msg)

        event = ChatStreamEvent(type="done", message_id=assistant_msg.id)
        yield f"data: {event.model_dump_json()}\n\n"

    except Exception:
        logger.exception("Chat streaming error")
        yield f"data: {json.dumps({'type': 'error', 'content': 'An internal error occurred. Please try again.'})}\n\n"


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
    return await _chat_session_or_404(db, session_id, user, selectinload(ChatSession.messages))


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


@router.post("/sessions/{session_id}/messages")
async def create_chat_message(
    session_id: uuid.UUID,
    payload: ChatMessageCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    search_index: SearchIndex = Depends(get_search_index),
    model_policy: ModelPolicy = Depends(get_model_policy),
    hub_access: HubAccess = Depends(get_hub_access),
):
    # Refused before anything is stored: the owner must be a member of the chat session's hub now.
    chat_session = await _chat_session_or_404(db, session_id, user)
    # Nor is anything searched: no passage of an archived hub is found for a new question (docs/adr/0002).
    await hub_access.ask(chat_session.hub_id)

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

    # Return SSE stream
    return StreamingResponse(
        _stream_chat_response(search_index, model_policy, db, hub_access, chat_session, user_msg),
        media_type="text/event-stream",
    )
