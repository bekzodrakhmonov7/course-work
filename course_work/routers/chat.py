"""Chat router: sessions + SSE streaming with RAG."""

import json
import uuid
from typing import AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.prompts import ChatPromptTemplate
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from course_work.deps import get_current_user, get_db
from course_work.models import Attachment, ChatMessage, ChatMessageRole, ChatSession, Page, User
from course_work.schemas import (
    ChatMessageCreate,
    ChatMessagePublic,
    ChatSessionCreate,
    ChatSessionDetailPublic,
    ChatSessionPublic,
    ChatSource,
    ChatStreamEvent,
)
from course_work.services.ai.factory import get_user_llm
from course_work.services.rag.retriever import HubScopedRetriever

router = APIRouter(prefix="/chat", tags=["chat"])

SYSTEM_PROMPT_TEMPLATE = """You are a helpful AI assistant for a knowledge management system. Use the following retrieved context from the user's knowledge base to answer their question. If the context doesn't contain enough information, say so honestly.

Retrieved context:
{context}

Answer the user's question based on the context above."""


def _messages_to_lc(history: list[ChatMessage]) -> list:
    """Convert DB ChatMessages to LangChain message objects."""
    lc_messages = []
    for msg in history:
        if msg.role == ChatMessageRole.user:
            lc_messages.append(HumanMessage(content=msg.content))
        elif msg.role == ChatMessageRole.assistant:
            lc_messages.append(AIMessage(content=msg.content))
    return lc_messages


def _format_docs(docs: list) -> str:
    """Join retrieved documents into a context string."""
    return "\n\n---\n\n".join(
        f"[Source {i+1}]: {doc.page_content}" for i, doc in enumerate(docs)
    )


async def _docs_to_sources(session: AsyncSession, docs: list) -> list[ChatSource]:
    """Convert retrieved Documents to ChatSource schemas with titles."""
    from uuid import UUID

    # Collect unique page_ids and attachment_ids for batch lookup
    page_ids: set[UUID] = set()
    attachment_ids: set[UUID] = set()
    for doc in docs:
        meta = doc.metadata
        pid = meta.get("page_id")
        if pid:
            page_ids.add(UUID(str(pid)))
        aid = meta.get("attachment_id")
        if aid:
            attachment_ids.add(UUID(str(aid)))

    # Batch query page titles
    page_titles: dict[str, str] = {}
    if page_ids:
        result = await session.execute(
            select(Page.id, Page.title).where(Page.id.in_(list(page_ids)))
        )
        for row in result.mappings():
            page_titles[str(row["id"])] = row["title"] or "Untitled page"

    # Batch query attachment filenames
    attachment_names: dict[str, str] = {}
    if attachment_ids:
        result = await session.execute(
            select(Attachment.id, Attachment.filename).where(Attachment.id.in_(list(attachment_ids)))
        )
        for row in result.mappings():
            attachment_names[str(row["id"])] = row["filename"] or "Unnamed file"

    sources = []
    for doc in docs:
        meta = doc.metadata
        source_type = meta.get("source_type", "page")
        attachment_id = meta.get("attachment_id")
        page_id = meta.get("page_id")

        if source_type == "attachment" and attachment_id:
            title = attachment_names.get(str(attachment_id), "Unknown attachment")
        else:
            title = page_titles.get(str(page_id), "Unknown page")

        sources.append(
            ChatSource(
                chunk_id=meta.get("chunk_id"),
                page_id=page_id,
                hub_id=meta.get("hub_id"),
                chunk_index=meta.get("chunk_index", 0),
                source_type=source_type,
                attachment_id=attachment_id,
                content=doc.page_content[:2000],
                title=title,
            )
        )
    return sources


async def _stream_chat_response(
    session: AsyncSession,
    chat_session: ChatSession,
    user_message: ChatMessage,
    user: User,
) -> AsyncGenerator[str, None]:
    """Run RAG + LLM and yield SSE events."""
    try:
        # Retrieve last messages for context window
        result = await session.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == chat_session.id)
            .order_by(ChatMessage.created_at.asc())
        )
        history = list(result)

        # Build retriever and retrieve relevant chunks
        # If the session has a hub_id, scope retrieval to that hub only.
        retriever = HubScopedRetriever(
            session=session,
            user=user,
            top_k=5,
            hub_scope=chat_session.hub_id,
        )
        docs = await retriever._aget_relevant_documents(user_message.content)
        sources = await _docs_to_sources(session, docs)

        # Yield sources event so UI can show citations immediately
        yield f"data: {json.dumps({'type': 'sources', 'sources': [s.model_dump(mode='json') for s in sources]})}\n\n"

        # Build LLM
        llm = await get_user_llm(session, user.id)
        if llm is None:
            yield f"data: {json.dumps({'type': 'error', 'content': 'No LLM configured. Please set up AI settings.'})}\n\n"
            return

        # Format context
        context = _format_docs(docs)

        # Build prompt messages
        system_msg = SystemMessage(content=SYSTEM_PROMPT_TEMPLATE.format(context=context))
        lc_history = _messages_to_lc(history)
        messages = [system_msg] + lc_history

        # Stream LLM response
        full_response = ""
        async for chunk in llm.astream(messages):
            content = chunk.content if hasattr(chunk, "content") else str(chunk)
            # Some providers (e.g. Google Gemini) return content as a list of
            # content blocks: [{"type": "text", "text": "...", ...}]. Extract text.
            if isinstance(content, list):
                content = "".join(
                    block.get("text", "") if isinstance(block, dict) else str(block)
                    for block in content
                )
            if content:
                full_response += content
                event = ChatStreamEvent(type="token", content=content)
                yield f"data: {event.model_dump_json()}\n\n"

        # Save assistant message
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

    except Exception as exc:
        yield f"data: {json.dumps({'type': 'error', 'content': str(exc)})}\n\n"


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

    # Save user message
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
