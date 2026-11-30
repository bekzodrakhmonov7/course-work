"""Chat router — Chatbot Interaction process."""

import json
import logging
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import AsyncGenerator, Callable

import anyio
from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse, StreamingResponse
from limits import parse as parse_limit
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from course_work.config import get_settings
from course_work.deps import (
    get_current_user,
    get_db,
    get_hub_access,
    get_model_giver,
    get_now,
    get_search_index,
    get_settings_for_tests,
)
from course_work.hub_access import HubAccess, HubAccessRefused, HubWithoutEmbeddingModel
from course_work.limits import Limit, refusal, utc_day
from course_work.models import (
    ChatMessage,
    ChatMessageRole,
    ChatSession,
    Hub,
    HubMembership,
    NotFoundReason,
    QuestionEnd,
    QuestionRecord,
    User,
)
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
    ModelLabel,
)
from course_work.security_events import EventType, ObjectType, Outcome
from course_work.security_events import record as record_event
from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import ModelGiver, ModelRefused
from course_work.services.ai.tei import ModelUnreachable
from course_work.services.ai_notice import ensure_acknowledged
from course_work.services.question_records import kept_days
from course_work.services.rag.ai_retrieval import (
    NOT_FOUND_SENTENCE,
    PROMPT_VERSION,
    ModelTimedOut,
    Usage,
    below_the_relevance_limit,
    retrieve_context,
    stream_answer,
    within_prompt_limit,
)
from course_work.services.rag.answer_memory import memory_key, remember, remembered, replayed_into, stored_parts
from course_work.services.rag.quotes import Answer, Part, sentences_given
from course_work.services.rag.served_sources import mark_outdated_and_gone
from course_work.services.search_index import QuestionNotEmbedded, SearchIndex
from course_work.services.usage import tokens_today
from course_work.settings_for_tests import SettingsForTests

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["chat"])

_ANSWERING_MODEL_UNAVAILABLE = "The hub's answering model is unavailable. Please tell a hub administrator."
# Without the reranking model no sentence can be judged to fit the question, and none is given unjudged (docs/adr/0023).
_RERANKING_MODEL_UNAVAILABLE = (
    "The wiki cannot judge now which parts of the documentation fit your question. Please try again later, or tell a "
    "system administrator if this goes on."
)

# An answer arrives part by part: no cache keeps it, and no proxy in front (nginx) holds it back until it is whole.
_STREAM_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def _stopped(refusal: HubAccessRefused, label: ModelLabel | None = None) -> str:
    """The note that ends an answer stopped while it was arriving: its asker was removed from the hub or the hub
    archived, or the hub lost its embedding model."""
    note = str(refusal) if isinstance(refusal, HubWithoutEmbeddingModel) else "You no longer have access to this hub"
    return _error(note, label)


def _error(content: str, label: ModelLabel | None = None) -> str:
    """The event that ends an answer the asker gets no more of, telling them why. Once the question was searched it
    carries the model label as far as the question went (FR-19): the answering model once asked, and whether the
    embedding model or the answering model sent it to the cloud."""
    event = {"type": "error", "content": content}
    if label is not None:
        event["model"] = label.model_dump(mode="json")
    return f"data: {json.dumps(event)}\n\n"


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


async def stream_chat_response(
    search_index: SearchIndex,
    model_giver: ModelGiver,
    session: AsyncSession,
    hub_access: HubAccess,
    chat_session: ChatSession,
    user_message: ChatMessage,
    asked_at: datetime,
    *,
    datamarking: bool = True,
) -> AsyncGenerator[str, None]:
    # Flow: load history → retrieve context → stream LLM answer, or the sentence of "not found"
    # Whether the answer may go on is asked before each part of it is sent or kept.
    hub_id = chat_session.hub_id
    started = time.monotonic()
    # The question record, filled in as the question goes. A question that reaches no end of its own was cut short:
    # the asker left, or lost the hub while the answer arrived.
    record = QuestionRecord(
        asker_id=chat_session.user_id,
        hub_id=hub_id,
        session_id=chat_session.id,
        question=user_message.content,
        found=[],
        answer="",
        asked_at=asked_at,
        end=QuestionEnd.stopped,
    )

    # The answer as it is built from the sentences given; None until the answering model is asked.
    built = None
    # The key of answer memory, of a first question once its passages are given; the answer remembered under it if any.
    memory = None
    replayed = None
    answer = None  # the asker's copy of the answer once it is whole, kept with the record even if the asker then leaves
    record_committed = False
    # The details of the answering model's failure, a security event kept with the record; None while it has not failed.
    provider_error = None
    # The model label as far as the question went, sent with an error too (FR-19); None until it was searched.
    label = None

    try:
        result = await session.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == chat_session.id)
            .order_by(ChatMessage.created_at.asc())
        )
        history = list(result)
        # The sentence of "not found" names the hub as it is when the question is asked.
        hub_name = await session.scalar(select(Hub.name).where(Hub.id == hub_id))

        searching = time.monotonic()
        passages, sources = await retrieve_context(
            search_index=search_index,
            session=session,
            query=user_message.content,
            chat_session=chat_session,
        )
        record.search_ms = _ms_since(searching)
        record.found = [passage.recorded() for passage in passages]
        # Where the question went, once searched: the hub's embedding model turned it into searchable form. The
        # answering model, once asked, is added to it.
        label = ModelLabel(location=passages.embedded_at) if passages.embedded_at else None

        if stopped := await hub_access.answer_stopped_by(hub_id):
            yield _stopped(stopped, label)
            return

        reason = None
        grounded = None
        usage = Usage()
        # The relevance limit is the first question's only: the history holds just the question asked now. A later
        # one, such as "and how many days?", is scored without the earlier exchanges and would fit no sentence for
        # that alone (docs/adr/0022).
        first_question = len(history) == 1
        if not passages:
            reason = NotFoundReason.unrelated
        else:
            try:
                settings = get_settings()
                # The best sentences of the passages found by the reranking model, numbered as quote numbers; judged
                # before any answering model is asked.
                reranking = model_giver.reranking_model()
                given = await sentences_given(
                    reranking.model,
                    user_message.content,
                    passages,
                    sources,
                    settings.sentences_given,
                )
                record.reranking_model = reranking.name
                record.reranking_scores = [s.score for s in given]
                if first_question and below_the_relevance_limit(given[0].score if given else None, reranking.limit):
                    raise _Unrelated
                # Asked immediately before the request; a model that is not given or fails is never replaced by another.
                answering = await model_giver.model(hub_id, Use.answering)
                # Kept with the answer as it is now: a later change of the hub's model or of the providers leaves it.
                went_to_cloud = "cloud" in (answering.location, label and label.location)
                label = ModelLabel(
                    provider=answering.provider,
                    name=answering.name,
                    location="cloud" if went_to_cloud else "on_premises",
                )
                record.provider, record.model, record.location = answering.provider, answering.name, answering.location
                record.prompt_version = PROMPT_VERSION
                # A prompt over its limit loses earlier exchanges, then the worst sentences; a sentence's number is
                # the same to the model, to the asker and in the record.
                sent, exchanges = within_prompt_limit(
                    [s.text for s in given],
                    history,
                    settings.chat_exchanges_sent,
                    settings.prompt_max_tokens,
                    datamarking,
                )
                checking = model_giver.checking_model()
                record.checking_model = checking.name
                given = given[: len(sent)]
                record.reranking_scores = [s.score for s in given]
                # The record keeps the passages whose sentences were given, best first.
                given_from = {s.source.chunk_id for s in given}
                record.found = [r for p, r in zip(passages, record.found) if p.id in given_from]
                if first_question:
                    # Only a first question is remembered: a later one is asked with the exchanges before it.
                    memory = memory_key(
                        user_message.content,
                        hub_id,
                        (answering.provider, answering.name, reranking.name, checking.name),
                        PROMPT_VERSION,
                        record.found,
                    )
                    replayed = await remembered(session, memory)

                async def sent_parts(parts):
                    for part in parts:
                        if stopped := await hub_access.answer_stopped_by(hub_id):
                            raise _Stopped(stopped)
                        if record.first_words_ms is None:
                            record.first_words_ms = _ms_since(started)
                        yield await _sentence_event(session, hub_id, part)

                if replayed is not None:
                    # The answer remembered, sent again in the same events without the answering or checking model.
                    replayed_into(record, replayed)
                    async for event in sent_parts(stored_parts(replayed.parts)):
                        yield event
                else:
                    built = Answer(given, checking=checking.model, checking_limit=checking.limit)
                    async for text in stream_answer(
                        answering.model,
                        sent,
                        history,
                        exchanges,
                        usage,
                        first_token_wait=settings.answer_first_token_wait_seconds,
                        between_tokens_wait=settings.answer_between_tokens_wait_seconds,
                        datamarking=datamarking,
                    ):
                        record.answer += text
                        async for event in sent_parts(await built.add(text)):
                            yield event
                    async for event in sent_parts(await built.end()):
                        yield event
            except _Unrelated:
                # Its best sentence fits the question less than the relevance limit: "not found" before any answering
                # model is asked.
                reason = NotFoundReason.unrelated
            except _Stopped as stopped:
                yield _stopped(stopped.refusal, label)
                return
            except ModelRefused as refused:
                # No provider was asked, so it is no provider's error, and asking again gets the same refusal. The
                # refusal names the model and why, never a key. The record ends failed with no model, as no model
                # was asked.
                logger.warning("The hub's answering model is not given: %s", refused)
                record.end = QuestionEnd.failed
                yield _error(_ANSWERING_MODEL_UNAVAILABLE, label)
                return
            except ModelUnreachable:
                # Only the reranking model's is raised here: the checking model's leaves the answer quotes alone.
                logger.warning("The reranking model cannot be reached")
                record.end = QuestionEnd.failed
                yield _error(_RERANKING_MODEL_UNAVAILABLE, label)
                return
            except ModelTimedOut:
                logger.warning("The answering model did not respond in time")
                record.end, provider_error = QuestionEnd.failed, {"model": record.model, "timed_out": True}
                yield _error("The AI model did not respond in time. Please try again.", label)
                return
            except Exception as exc:
                # The type only: a provider's message may quote what it was sent.
                logger.warning("The answering model failed: %s", type(exc).__name__)
                record.end = QuestionEnd.failed
                if record.model is not None:
                    provider_error = {"model": record.model}
                yield _error("The AI provider returned an error. Please try again.", label)
                return
            finally:
                # As the provider reported them once the model finished; none when it was cut short.
                record.tokens_in, record.tokens_out = usage.tokens_in, usage.tokens_out

        # The unfinished answer of someone removed meanwhile, or of a hub archived or without its embedding model
        # meanwhile, is not kept.
        if stopped := await hub_access.answer_stopped_by(hub_id):
            yield _stopped(stopped, label)
            return
        if built is not None:
            _built_into(record, built)
            if not built.shown:
                # "Not found" after the model: the answer showed no quote, whatever its words.
                reason = NotFoundReason.unanswered
        if reason is not None:
            record.answer = NOT_FOUND_SENTENCE.format(hub=hub_name)
            record.end, record.reason = QuestionEnd.not_found, reason
            content, parts = record.answer, None
        else:
            grounded = True
            record.end = QuestionEnd.unsupported if record.invented else QuestionEnd.answered
            if replayed is not None:
                content, parts = replayed.content, replayed.parts
            else:
                content, parts = built.content, [part.stored() for part in built.parts]
        # Remembered: a first question that ended answered with its sentences checked, not one given as quotes alone.
        to_remember = (
            memory if replayed is None and record.end is QuestionEnd.answered and not built.unchecked else None
        )
        answer = ChatMessage(
            session_id=chat_session.id,
            role=ChatMessageRole.assistant,
            content=content,
            sources=None if parts is not None else [],
            parts=parts,
            grounded=grounded,
            model_provider=label and label.provider,
            model_name=label and label.name,
            model_location=label and label.location,
        )
        if reason is not None:
            # Sent before it is kept, as an answer's sentences are; it is whole, so the asker leaving now still keeps it.
            record.first_words_ms = _ms_since(started)
            event = ChatStreamEvent(type="not_found", content=content)
            yield f"data: {event.model_dump_json()}\n\n"
        # The answer is whole: it and its record are kept together, before anything more is sent, and the asker
        # leaving now cuts neither short. A failed commit keeps neither; the record is then written failed.
        with anyio.CancelScope(shield=True):
            await _keep(session, record, started, asked_at, answer, to_remember)
            record_committed = True
            await session.refresh(answer)

        event = ChatStreamEvent(type="done", message_id=answer.id, grounded=grounded, model=label)
        yield f"data: {event.model_dump_json()}\n\n"

    except Exception as exc:
        # The type only, as for the answering model: a message or traceback may quote the question or the answer.
        logger.error("Chat streaming error: %s", type(exc).__name__)
        if not record_committed:
            record.end, answer = QuestionEnd.failed, None
        if isinstance(exc, QuestionNotEmbedded):
            label = ModelLabel(location=exc.location)
        yield _error("An internal error occurred. Please try again.", label)
    finally:
        # Also when the asker leaves: the stream is then cancelled, or closed where it stood. A record not committed
        # yet is written here, with the answer if that was whole.
        if not record_committed:
            with anyio.CancelScope(shield=True):
                # A stopped or failed answer keeps what was built of it as far as it arrived.
                if answer is None and built is not None:
                    _built_into(record, built)
                try:
                    await session.rollback()  # a failure may have left the transaction unusable
                    if provider_error is not None:
                        # Its provider and model, never the provider's message, which may quote the question.
                        await record_event(
                            session,
                            EventType.provider_error,
                            actor=await session.get(User, record.asker_id),
                            target=(ObjectType.provider, record.provider),
                            hub=hub_id,
                            outcome=Outcome.failure,
                            details=provider_error,
                        )
                    await _keep(session, record, started, asked_at, answer)
                except Exception as exc:
                    logger.error("The question record could not be kept: %s", type(exc).__name__)


class _Unrelated(Exception):
    """The first question of a chat session whose best sentence the reranking model scores below the relevance limit."""


class _Stopped(Exception):
    """The answer may not go on: its asker lost the hub, or the hub its embedding model, while it arrived."""

    def __init__(self, refusal: HubAccessRefused):
        super().__init__(str(refusal))
        self.refusal = refusal


async def _sentence_event(session: AsyncSession, hub_id: uuid.UUID, part: Part) -> str:
    """The `sentence` event of a verified sentence: its text, its quote numbers and its quotes not shown before, each
    marked outdated or gone as it is now, as a source is. A removed sentence's `removed` event, and an unchecked one's
    `unchecked` event, has its quotes only."""
    quotes = await mark_outdated_and_gone(session, hub_id, part.quotes)
    if part.kind != "verified":
        event = ChatStreamEvent(type=part.kind, quotes=quotes)
    else:
        event = ChatStreamEvent(type="sentence", content=part.text, quote_numbers=part.quote_numbers, quotes=quotes)
    return f"data: {event.model_dump_json()}\n\n"


def _built_into(record: QuestionRecord, built: Answer) -> None:
    """What the question record keeps of the answer built: the quotes shown, the invented quote numbers and the removed
    sentences."""
    record.named = [q.number for q in built.shown]
    record.invented = list(built.invented)
    record.removed = [
        {
            "text": part.text,
            "quote_numbers": part.quote_numbers,
            "reason": removal.reason,
            "probability": removal.probability,
        }
        for part, removal in built.removed
    ]
    record.quotes = [
        {
            "number": q.number,
            "text": q.content,
            "version_id": q.version_id and str(q.version_id),
            "page_id": str(q.page_id),
            "attachment_id": q.attachment_id and str(q.attachment_id),
        }
        for q in built.shown
    ]


def _ms_since(moment: float) -> int:
    return round((time.monotonic() - moment) * 1000)


async def _keep(
    session: AsyncSession,
    record: QuestionRecord,
    started: float,
    asked_at: datetime,
    answer: ChatMessage | None = None,
    memory: str | None = None,
) -> None:
    """Commit the question record, and the answer kept with it if any, in one transaction; a failure rolls back both.
    The answer is remembered under the key `memory` if given, in the same transaction."""
    record.total_ms = _ms_since(started)
    record.kept_until = asked_at + timedelta(days=await kept_days(session))
    session.add_all([record] if answer is None else [answer, record])
    try:
        if memory is not None:
            await remember(session, memory, record, answer.content, answer.parts)
        await session.commit()
    except Exception:
        await session.rollback()
        raise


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
async def read_chat_limits(_: User = Depends(get_current_user)) -> ChatLimits:
    """The limits the question box keeps to, as the installation sets them."""
    return ChatLimits(question_max_chars=get_settings().question_max_chars)


async def _past_a_limit(db: AsyncSession, user: User, hub_id: uuid.UUID, question: str, now: datetime) -> JSONResponse | None:
    """The refusal of `question` by the first limit it is past, length, questions per minute, the person's tokens
    today, then the hub's, recorded as a `limit_refused` event of the person in the hub; None when it is past none,
    and then it counts towards the person's questions per minute."""
    settings = get_settings()
    # The person's questions of the last 60 s, keyed by the person and not the address: people behind one address each
    # get theirs. A refused question is not counted. Kept by the limiter's clock.
    per_minute = parse_limit(f"{settings.questions_per_minute}/minute")
    keys = (Limit.question_rate.value, str(user.id))
    # The daily limits open again at the next UTC midnight.
    next_day = utc_day(now)[1]
    if len(question) > settings.question_max_chars:
        limit, given = Limit.question_length, {"longest": settings.question_max_chars, "length": len(question)}
    elif not questions_limiter.test(per_minute, *keys):
        oldest_ends_at, _ = questions_limiter.get_window_stats(per_minute, *keys)
        retry_at = datetime.fromtimestamp(oldest_ends_at, UTC)
        limit, given = Limit.question_rate, {"retry_at": retry_at, "now": datetime.now(UTC), "questions": per_minute.amount}
    elif await tokens_today(db, now, asker_id=user.id) >= settings.user_daily_tokens:
        limit, given = Limit.user_daily_tokens, {"retry_at": next_day, "now": now}
    elif await tokens_today(db, now, hub_id=hub_id) >= settings.hub_daily_tokens:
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

    # Return SSE stream
    return StreamingResponse(
        stream_chat_response(
            search_index,
            model_giver,
            db,
            hub_access,
            chat_session,
            user_msg,
            now(),
            datamarking=not settings_for_tests.datamarking_off,
        ),
        media_type="text/event-stream",
        headers=_STREAM_HEADERS,
    )
