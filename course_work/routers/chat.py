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

from course_work.deps import get_current_user, get_db, get_hub_or_404, require_hub_access
from course_work.models import ChatMessage, ChatMessageRole, ChatSession, User
from course_work.schemas import (
    ChatMessageCreate,
    ChatMessagePublic,
    ChatSessionCreate,
    ChatSessionDetailPublic,
    ChatSessionPublic,
    ChatStreamEvent,
)
from course_work.services.rag.ai_retrieval import NO_RESULTS_MESSAGE, retrieve_context, stream_answer

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])


async def _stream_chat_response(
    session: AsyncSession,
    chat_session: ChatSession,
    user_message: ChatMessage,
    user: User,
) -> AsyncGenerator[str, None]:
    """BPMN State Machine (SM1) — Chatbot Question Flow.

    State Machine:
        [START] ──submit_question──► INITIATED ──question_received──►
            RECEIVING ──history_loaded──► RETRIEVING ──chunks_ranked──►
            ◇ DECISION ◇ "chunks found?"
                ├── NO  ──► NOT_FOUND (terminal)    ──saved──► COMPLETED ──► END
                └── YES ──► GENERATING ──llm_stream_complete──►
                                GENERATED (terminal) ──saved──► COMPLETED ──► END
    """
    try:
        # ── STATE: INITIATED ────────────────────────────────────────
        # entry: log_start          → log "user question received"
        # exit:  send_pending       → no-op (sources will be sent later)
        # The user has submitted a technical question. It was already
        # saved as a user ChatMessage by the endpoint before this
        # generator was called.
        # transition: question_received → next state

        # ── STATE: RECEIVING ────────────────────────────────────────
        # entry: load_history       → load conversation history for LLM
        # exit:  validate_message    → implicit (already validated by API)
        result = await session.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == chat_session.id)
            .order_by(ChatMessage.created_at.asc())
        )
        history = list(result)
        # transition: history_loaded → next state

        # ── STATE: RETRIEVING ───────────────────────────────────────
        # entry: query_vector_db    → delegate to AI Retrieval Logic
        # exit:  rank_results        → cosine distance ordering
        docs, sources = await retrieve_context(
            session=session,
            user=user,
            query=user_message.content,
            hub_scope=chat_session.hub_id,
        )

        # Emit sources event so UI can show citations immediately
        yield f"data: {json.dumps({'type': 'sources', 'sources': [s.model_dump(mode='json') for s in sources]})}\n\n"
        # transition: chunks_ranked → next state

        # ── DECISION: "Are relevant context chunks found?" ──────────
        if not docs:
            # ── STATE: NOT_FOUND (terminal) ───────────────────────
            # entry: prepare_canned_message  → set NO_RESULTS_MESSAGE
            # exit:  persist_message         → save to Chat History DB
            # No relevant chunks were found. Return a canned message
            # without calling the LLM. The user can submit a new
            # question (loops back to START).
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
            # transition: saved → COMPLETED (handled after GENERATED branch)
            return

        # ── STATE: GENERATING ───────────────────────────────────────
        # entry: stream_llm  → call LLM, yield tokens to client
        # exit:  persist_answer → save to Chat History DB
        full_response = ""
        try:
            async for token in stream_answer(docs, history):
                full_response += token
                event = ChatStreamEvent(type="token", content=token)
                yield f"data: {event.model_dump_json()}\n\n"
        except RuntimeError as exc:
            logger.warning("LLM provider error: %s", exc)
            yield f"data: {json.dumps({'type': 'error', 'content': 'The AI provider returned an error. Please try again.'})}\n\n"
            return
        # transition: llm_stream_complete → next state

        # ── STATE: GENERATED (terminal) ────────────────────────────
        # entry: persist_answer → save assistant message + sources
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
        # transition: saved → COMPLETED (common path for both branches)

    except Exception:
        logger.exception("Chat streaming error")
        yield f"data: {json.dumps({'type': 'error', 'content': 'An internal error occurred. Please try again.'})}\n\n"


@router.get("/sessions", response_model=list[ChatSessionPublic])
async def list_chat_sessions(
    hub_id: uuid.UUID | None = None,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    stmt = select(ChatSession).where(ChatSession.user_id == user.id)
    if hub_id is not None:
        stmt = stmt.where(ChatSession.hub_id == hub_id)
    else:
        stmt = stmt.where(ChatSession.hub_id.is_(None))
    stmt = stmt.order_by(ChatSession.updated_at.desc())
    result = await db.scalars(stmt)
    return list(result)


@router.post("/sessions", response_model=ChatSessionPublic, status_code=status.HTTP_201_CREATED)
async def create_chat_session(
    payload: ChatSessionCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if payload.hub_id is not None:
        await get_hub_or_404(db, payload.hub_id)
        await require_hub_access(db, payload.hub_id, user)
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
    result = await db.scalars(
        select(ChatSession)
        .where(ChatSession.id == session_id, ChatSession.user_id == user.id)
        .options(selectinload(ChatSession.messages))
    )
    session = result.first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
    return session


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_chat_session(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    result = await db.scalars(
        select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user.id)
    )
    session = result.first()
    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")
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
):
    # Verify session ownership
    result = await db.scalars(
        select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user.id)
    )
    chat_session = result.first()
    if not chat_session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Session not found")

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
        _stream_chat_response(db, chat_session, user_msg, user),
        media_type="text/event-stream",
    )
