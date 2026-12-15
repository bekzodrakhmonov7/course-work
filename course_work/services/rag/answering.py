"""Answering a question in a hub: from the question asked in a chat session to the answer and its question record kept.

`answer_question` gives what the asker is to be shown as typed events: the sentences of the answer as they are built,
the sentence of "not found", the end of the answer or why there is no more of it. It never raises: every failure
ends in `Failed`, and the question record is kept however the question ends, also when the caller stops reading
(`aclose`) or is cancelled. It knows nothing of HTTP or SSE.

Asked before the question is given here, and not again: the chat session is the asker's, the hub is not archived, the
asker was told what the chat is, and the question is past no limit (`routers/chat.py`). Asked here, before each part
is sent and once more before the answer is kept: whether the answer may go on (`HubAccess.answer_stopped_by`).
"""

import logging
import time
import uuid
from collections.abc import AsyncIterator
from typing import Any
from contextlib import aclosing
from dataclasses import dataclass
from datetime import datetime, timedelta

import anyio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.database import asker_of
from course_work.hub_access import HubAccess, HubAccessRefused, HubWithoutEmbeddingModel
from course_work.models import (
    ChatMessage,
    ChatMessageRole,
    ChatSession,
    Hub,
    NotFoundReason,
    QuestionEnd,
    QuestionRecord,
    User,
)
from course_work.schemas import ChatSource, ModelLabel, ServedSource
from course_work.security_events import EventType, ObjectType, Outcome
from course_work.security_events import record as record_event
from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import ModelGiver, ModelRefused
from course_work.services.ai.tei import ModelUnreachable
from course_work.services.assistant_settings import ASSISTANT
from course_work.services.indexing_settings import INDEXING_SETTINGS
from course_work.services.question_records import kept_days
from course_work.services.search_index import QuestionNotEmbedded, SearchIndex

from . import answer_memory
from .ai_retrieval import (
    NOT_FOUND_SENTENCE,
    PROMPT_VERSION,
    ModelTimedOut,
    Usage,
    below_the_relevance_limit,
    sources_of,
    stream_answer,
    within_prompt_limit,
)
from .given import Given, Numbers, Searched, searched
from .quotes import Answer, Part, SentenceGiven
from .served_sources import mark_outdated_and_gone

logger = logging.getLogger(__name__)

ANSWERING_MODEL_UNAVAILABLE = "The hub's answering model is unavailable. Please tell a hub administrator."
# Without the reranking model no sentence can be judged to fit the question, and none is given unjudged (docs/adr/0023).
RERANKING_MODEL_UNAVAILABLE = (
    "The wiki cannot judge now which parts of the documentation fit your question. Please try again later, or tell a "
    "system administrator if this goes on."
)
NO_LONGER_A_MEMBER = "You no longer have access to this hub"
TIMED_OUT = "The AI model did not respond in time. Please try again."
PROVIDER_FAILED = "The AI provider returned an error. Please try again."
INTERNAL_ERROR = "An internal error occurred. Please try again."


# ----- what the asker is shown -----


@dataclass(frozen=True)
class Sentence:
    """A verified sentence of the answer: its text, its quote numbers and its quotes not shown before, each marked
    outdated or gone as it is now."""

    content: str
    quote_numbers: list[int]
    quotes: list[ServedSource]


@dataclass(frozen=True)
class Removed:
    """A removed sentence: its quotes not shown before, never its text or why."""

    quotes: list[ServedSource]


@dataclass(frozen=True)
class Unchecked:
    """A sentence the checking model could not check: its quotes not shown before, never its text."""

    quotes: list[ServedSource]


@dataclass(frozen=True)
class NotFound:
    """The sentence of "not found", whole; sent before the answer is kept."""

    content: str


@dataclass(frozen=True)
class Done:
    """The answer has ended and is kept: the answer's message, whether it is grounded, its model label, and whether the
    answer was cut at the most tokens its model is asked for (`ANSWER_ROOM_TOKENS`)."""

    message_id: uuid.UUID
    grounded: bool | None
    label: ModelLabel | None
    cut: bool = False


@dataclass(frozen=True)
class Failed:
    """The asker gets no more of the answer, and why. Once the question was searched it carries the model label as far
    as the question went (FR-19)."""

    note: str
    label: ModelLabel | None


Event = Sentence | Removed | Unchecked | NotFound | Done | Failed


async def answer_question(
    session: AsyncSession,
    chat_session: ChatSession,
    question: ChatMessage,
    *,
    search_index: SearchIndex,
    model_giver: ModelGiver,
    hub_access: HubAccess,
    asked_at: datetime,
    datamarking: bool = True,
) -> AsyncIterator[Event]:
    """Answer `question`, the asker's message already kept in `chat_session`, as asked at `asked_at`.

    `session` acts for the asker; it is committed as the answer and its question record are kept. `hub_access` is the
    asker's. `datamarking` marks the passages in the prompt (`ai_retrieval`).
    """
    asking = _Asking(session, chat_session, question, search_index, model_giver, hub_access, asked_at, datamarking)
    async with aclosing(asking.events()) as events:
        async for event in events:
            yield event


# ----- a question as it goes -----


class _Unrelated(Exception):
    """The first question of a chat session whose best sentence the reranking model scores below the relevance limit."""


class _Stopped(Exception):
    """The answer may not go on: its asker lost the hub, or the hub its embedding model, while it arrived."""

    def __init__(self, refusal: HubAccessRefused):
        super().__init__(str(refusal))
        self.refusal = refusal


class _Asking:
    """One question as it goes: retrieve, decide "unrelated", give the sentences within the prompt's limit, answer or
    replay, end, keep. Holds the question record, filled in as the question goes, and what is kept with it."""

    def __init__(
        self,
        session: AsyncSession,
        chat_session: ChatSession,
        question: ChatMessage,
        search_index: SearchIndex,
        model_giver: ModelGiver,
        hub_access: HubAccess,
        asked_at: datetime,
        datamarking: bool,
    ):
        self.session = session
        self.chat_session = chat_session
        self.question = question.content
        self.search_index = search_index
        self.model_giver = model_giver
        self.hub_access = hub_access
        self.asked_at = asked_at
        self.datamarking = datamarking
        self.hub_id = chat_session.hub_id
        self.started = time.monotonic()
        # A question that reaches no end of its own was cut short: the asker left, or lost the hub while the answer
        # arrived.
        self.record = QuestionRecord(
            asker_id=chat_session.user_id,
            hub_id=self.hub_id,
            session_id=chat_session.id,
            question=question.content,
            found=[],
            answer="",
            asked_at=asked_at,
            end=QuestionEnd.stopped,
            answer_cut=False,
        )
        # The answer as it is built from the sentences given; None until the answering model is asked.
        self.built: Answer | None = None
        # The key of answer memory, of a first question once its passages are given; the answer remembered under it.
        self.memory_key: str | None = None
        self.replayed = None
        # The asker's copy of the answer once it is whole, kept with the record even if the asker then leaves.
        self.answer: ChatMessage | None = None
        self.kept = False
        # The details of the answering model's failure, a security event kept with the record; None while it has not
        # failed.
        self.provider_error: dict | None = None
        # The model label as far as the question went, sent with a failure too (FR-19); None until it was searched.
        self.label: ModelLabel | None = None
        self.usage = Usage()
        self.reason: NotFoundReason | None = None

    async def events(self) -> AsyncIterator[Event]:
        try:
            async with aclosing(self._answered()) as events:
                async for event in events:
                    yield event
        except Exception as exc:
            # The type only, as for the answering model: a message or traceback may quote the question or the answer.
            logger.error("Chat streaming error: %s", type(exc).__name__)
            if not self.kept:
                self.record.end, self.answer = QuestionEnd.failed, None
            if isinstance(exc, QuestionNotEmbedded):
                self.label = ModelLabel(location=exc.location)
            yield Failed(INTERNAL_ERROR, self.label)
        finally:
            # Also when the asker leaves: the answer is then cancelled, or closed where it stood. A record not kept yet
            # is written here, with the answer if that was whole.
            if not self.kept:
                with anyio.CancelScope(shield=True):
                    await self._keep_cut_short()

    async def _answered(self) -> AsyncIterator[Event]:
        history = list(
            await self.session.scalars(
                select(ChatMessage)
                .where(ChatMessage.session_id == self.chat_session.id)
                .order_by(ChatMessage.created_at.asc())
            )
        )
        # The sentence of "not found" names the hub as it is when the question is asked.
        hub_name = await self.session.scalar(select(Hub.name).where(Hub.id == self.hub_id))

        settings = await ASSISTANT.get(self.session)
        numbers = Numbers.of(settings, await INDEXING_SETTINGS.get(self.session))
        search, sources = await self._retrieved(numbers)
        if stopped := await self.hub_access.answer_stopped_by(self.hub_id):
            yield self._stopped(stopped)
            return

        if not search.found:
            self.reason = NotFoundReason.unrelated
        else:
            try:
                async for event in self._built(search, sources, history, settings):
                    yield event
            except _Unrelated:
                # Its best sentence fits the question less than the relevance limit: "not found" before any answering
                # model is asked.
                self.reason = NotFoundReason.unrelated
            except _Stopped as stopped:
                yield self._stopped(stopped.refusal)
                return
            except ModelRefused as refused:
                # No provider was asked, so it is no provider's error, and asking again gets the same refusal. The
                # refusal names the model and why, never a key. The record ends failed with no model, as no model
                # was asked.
                logger.warning("The hub's answering model is not given: %s", refused)
                self.record.end = QuestionEnd.failed
                yield Failed(ANSWERING_MODEL_UNAVAILABLE, self.label)
                return
            except ModelUnreachable:
                # Only the reranking model's is raised here: the checking model's leaves the answer quotes alone.
                logger.warning("The reranking model cannot be reached")
                self.record.end = QuestionEnd.failed
                yield Failed(RERANKING_MODEL_UNAVAILABLE, self.label)
                return
            except ModelTimedOut:
                logger.warning("The answering model did not respond in time")
                self.record.end = QuestionEnd.failed
                self.provider_error = {"model": self.record.model, "timed_out": True}
                yield Failed(TIMED_OUT, self.label)
                return
            except Exception as exc:
                # The type only: a provider's message may quote what it was sent.
                logger.warning("The answering model failed: %s", type(exc).__name__)
                self.record.end = QuestionEnd.failed
                if self.record.model is not None:
                    self.provider_error = {"model": self.record.model}
                yield Failed(PROVIDER_FAILED, self.label)
                return
            finally:
                # As the provider reported them once the model finished; none when it was cut short.
                self.record.tokens_in, self.record.tokens_out = self.usage.tokens_in, self.usage.tokens_out

        # The unfinished answer of someone removed meanwhile, or of a hub archived or without its embedding model
        # meanwhile, is not kept.
        if stopped := await self.hub_access.answer_stopped_by(self.hub_id):
            yield self._stopped(stopped)
            return
        grounded, to_remember = self._ended(hub_name)
        if self.reason is not None:
            # Sent before it is kept, as an answer's sentences are; it is whole, so the asker leaving now still keeps it.
            self.record.first_words_ms = _ms_since(self.started)
            yield NotFound(self.answer.content)
        # The answer is whole: it and its record are kept together, before anything more is sent, and the asker
        # leaving now cuts neither short. A failed commit keeps neither; the record is then written failed.
        with anyio.CancelScope(shield=True):
            await self._keep(self.answer, to_remember)
            self.kept = True
            await self.session.refresh(self.answer)
        yield Done(self.answer.id, grounded, self.label, self.record.answer_cut)

    async def _retrieved(self, numbers: Numbers) -> tuple[Searched, list[ChatSource]]:
        """The question once searched (`given.searched`), with the wiki's `numbers`, and the sources of the passages
        found; the record and the label say so. The search is told who asks and in which chat session (SR-04): a
        chat session is only found while its owner is a member of its hub."""
        searching = time.monotonic()
        search = await searched(
            self.search_index,
            question=self.question,
            hub=self.hub_id,
            asker=asker_of(self.session),
            chat_session=self.chat_session.id,
            numbers=numbers,
        )
        sources = await sources_of(self.session, search.found)
        self.record.search_ms = _ms_since(searching)
        self.record.found = [passage.recorded() for passage in search.found]
        # Where the question went, once searched: the hub's embedding model turned it into searchable form. The
        # answering model, once asked, is added to it.
        self.label = ModelLabel(location=search.found.embedded_at) if search.found.embedded_at else None
        return search, sources

    async def _built(
        self, search: Searched, sources: list[ChatSource], history: list[ChatMessage], settings: dict[str, Any]
    ) -> AsyncIterator[Event]:
        """The answer's parts, built by the answering model from the sentences given, or replayed from answer memory.
        Raises `_Unrelated` before any answering model is asked."""
        # The relevance limit is the first question's only: the history holds just the question asked now. A later
        # one, such as "and how many days?", is scored without the earlier exchanges and would fit no sentence for
        # that alone (docs/adr/0022).
        first_question = len(history) == 1
        # The best sentences of the passages found by the reranking model, each with its neighbours, numbered as quote
        # numbers in the order of reading; judged, by the best score of all it scored, before any answering model is
        # asked.
        reranking = self.model_giver.reranking_model()
        given = await search.given(reranking.model)
        self.record.reranking_model = reranking.name
        self._record_given(given)
        if first_question and below_the_relevance_limit(given.best_score, reranking.limit):
            raise _Unrelated
        # Asked immediately before the request; a model that is not given or fails is never replaced by another.
        answering = await self.model_giver.model(self.hub_id, Use.answering)
        # Kept with the answer as it is now: a later change of the hub's model or of the providers leaves it.
        went_to_cloud = "cloud" in (answering.location, self.label and self.label.location)
        self.label = ModelLabel(
            provider=answering.provider,
            name=answering.name,
            location="cloud" if went_to_cloud else "on_premises",
        )
        self.record.provider, self.record.model = answering.provider, answering.name
        self.record.location = answering.location
        self.record.prompt_version = PROMPT_VERSION
        # A prompt over its limit loses earlier exchanges, then the worst chosen sentences, each with the neighbours no
        # other needs: whether it fits is the prompt's to say, and what is then given, numbered after the cut, is
        # `given`'s, so a sentence's number is the same to the model, to the asker and in the record.
        given, exchanges = within_prompt_limit(
            given,
            history,
            settings["chat_exchanges_sent"],
            settings["prompt_max_tokens"],
            self.datamarking,
        )
        checking = self.model_giver.checking_model()
        self.record.checking_model = checking.name
        self._record_given(given)
        # The record keeps the passages whose sentences were given, best first.
        self.record.found = [passage.recorded() for passage in given.passages_kept]
        if first_question:
            # Only a first question is remembered: a later one is asked with the exchanges before it.
            self.memory_key = answer_memory.memory_key(
                self.question,
                self.hub_id,
                (answering.provider, answering.name, reranking.name, checking.name),
                PROMPT_VERSION,
                self.record.found,
                [(sentence.passage.id, sentence.text) for sentence in given.sentences],
                search.numbers.neighbours_each_side,
            )
            self.replayed = await answer_memory.remembered(self.session, self.memory_key)

        if self.replayed is not None:
            # The answer remembered, sent again in the same events without the answering or checking model.
            answer_memory.replayed_into(self.record, self.replayed)
            async for event in self._sent(answer_memory.stored_parts(self.replayed.parts)):
                yield event
            return
        # Each sentence given with the source of its passage, in the order of the quote numbers.
        source_of = {source.chunk_id: source for source in sources}
        quoted = [SentenceGiven(s.text, source_of[s.passage.id], s.score) for s in given.sentences]
        self.built = Answer(quoted, checking=checking.model, checking_limit=checking.limit)
        async for text in stream_answer(
            answering.model,
            given.sentences,
            history,
            exchanges,
            self.usage,
            first_token_wait=settings["answer_first_token_wait_seconds"],
            between_tokens_wait=settings["answer_between_tokens_wait_seconds"],
            datamarking=self.datamarking,
        ):
            self.record.answer += text
            async for event in self._sent(await self.built.add(text)):
                yield event
        # Cut at the most tokens the model is asked for, its last sentence is checked and shown only if it is finished.
        self.record.answer_cut = self.usage.cut
        ended = await (self.built.cut() if self.usage.cut else self.built.end())
        async for event in self._sent(ended):
            yield event

    def _record_given(self, given: Given) -> None:
        """The question record keeps the reranking scores of what `given` holds and how each was given."""
        self.record.reranking_scores, self.record.given_as = given.scores, given.given_as

    async def _sent(self, parts) -> AsyncIterator[Event]:
        """The events of `parts`, each sent only while the answer may go on."""
        for part in parts:
            if stopped := await self.hub_access.answer_stopped_by(self.hub_id):
                raise _Stopped(stopped)
            if self.record.first_words_ms is None:
                self.record.first_words_ms = _ms_since(self.started)
            yield await self._event_of(part)

    async def _event_of(self, part: Part) -> Event:
        quotes = await mark_outdated_and_gone(self.session, self.hub_id, part.quotes)
        if part.kind == "removed":
            return Removed(quotes)
        if part.kind == "unchecked":
            return Unchecked(quotes)
        return Sentence(part.text, part.quote_numbers, quotes)

    def _ended(self, hub_name: str) -> tuple[bool | None, str | None]:
        """End the record and make the asker's copy of the answer: "not found", or the answer built or replayed.
        Returns whether it is grounded, and the key it is to be remembered under, if any."""
        record, built = self.record, self.built
        if built is not None:
            built.kept_in(record)
            if not built.shown:
                # "Not found" after the model: the answer showed no quote, whatever its words.
                self.reason = NotFoundReason.unanswered
        grounded = None
        if self.reason is not None:
            if self.reason is NotFoundReason.unanswered:
                record.model_answer = record.answer
            record.answer = NOT_FOUND_SENTENCE.format(hub=hub_name)
            record.end, record.reason = QuestionEnd.not_found, self.reason
            content, parts = record.answer, None
        else:
            grounded = True
            record.end = QuestionEnd.unsupported if record.invented else QuestionEnd.answered
            if self.replayed is not None:
                content, parts = self.replayed.content, self.replayed.parts
            else:
                content, parts = built.content, [part.stored() for part in built.parts]
        # Remembered: a first question that ended answered with its sentences checked, not one given as quotes alone,
        # nor one cut at the most tokens its model is asked for.
        to_remember = (
            self.memory_key
            if self.replayed is None
            and record.end is QuestionEnd.answered
            and not built.unchecked
            and not record.answer_cut
            else None
        )
        self.answer = ChatMessage(
            session_id=self.chat_session.id,
            role=ChatMessageRole.assistant,
            content=content,
            sources=None if parts is not None else [],
            parts=parts,
            grounded=grounded,
            model_provider=self.label and self.label.provider,
            model_name=self.label and self.label.name,
            model_location=self.label and self.label.location,
        )
        return grounded, to_remember

    def _stopped(self, refusal: HubAccessRefused) -> Failed:
        """The end of an answer stopped while it was arriving: its asker was removed from the hub or the hub archived,
        or the hub lost its embedding model."""
        note = str(refusal) if isinstance(refusal, HubWithoutEmbeddingModel) else NO_LONGER_A_MEMBER
        return Failed(note, self.label)

    async def _keep_cut_short(self) -> None:
        """Write the record of a question that did not end kept: stopped, failed or cut short, with the answer if that
        was whole, and the answering model's failure as a security event."""
        session, record = self.session, self.record
        # A stopped or failed answer keeps what was built of it as far as it arrived.
        if self.answer is None and self.built is not None:
            self.built.kept_in(record)
        try:
            await session.rollback()  # a failure may have left the transaction unusable
            if self.provider_error is not None:
                # Its provider and model, never the provider's message, which may quote the question.
                await record_event(
                    session,
                    EventType.provider_error,
                    actor=await session.get(User, record.asker_id),
                    target=(ObjectType.provider, record.provider),
                    hub=self.hub_id,
                    outcome=Outcome.failure,
                    details=self.provider_error,
                )
            await self._keep(self.answer)
        except Exception as exc:
            logger.error("The question record could not be kept: %s", type(exc).__name__)

    async def _keep(self, answer: ChatMessage | None, memory_key: str | None = None) -> None:
        """Commit the question record, and the answer kept with it if any, in one transaction; a failure rolls back
        both. The answer is remembered under the key `memory_key` if given, in the same transaction."""
        session, record = self.session, self.record
        record.total_ms = _ms_since(self.started)
        record.kept_until = self.asked_at + timedelta(days=await kept_days(session))
        session.add_all([record] if answer is None else [answer, record])
        try:
            if memory_key is not None:
                await answer_memory.remember(session, memory_key, record, answer.content, answer.parts)
            await session.commit()
        except Exception:
            await session.rollback()
            raise


def _ms_since(moment: float) -> int:
    return round((time.monotonic() - moment) * 1000)
