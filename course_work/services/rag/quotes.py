"""Answers built from quotes (docs/adr/0023; GLOSSARY "Quote", "Quote number", "Verified sentence", "Removed sentence").

The passages found are cut into sentences; the reranking model scores each against the question, and the best are
given to the answering model, numbered from 1 in order of score: their numbers are the quote numbers. The answer the
model writes is held back and cut into sentences as it arrives, and each whole sentence is judged in turn: one naming
no quote given is dropped, never shown; one naming at least one becomes a part of the answer, with its quotes not shown
before: a verified sentence, or a removed sentence, whose quotes stand alone, if it holds a number they do not (the
number rule) or its meaning does not follow from them by the checking model (the checking limit). A removed sentence
whose quotes were all shown before is no part: the question record alone keeps it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Literal, Protocol, Sequence

from course_work.models import QuestionRecord
from course_work.schemas import ChatSource
from course_work.services.ai.tei import ModelUnreachable
from course_work.services.search_index import Passage, words

from .ai_retrieval import quote_numbers, without_quote_numbers
from .sentences import complete_sentences, sentences

logger = logging.getLogger(__name__)


class Reranking(Protocol):
    async def scores(self, query: str, texts: Sequence[str]) -> list[float]: ...


class Checking(Protocol):
    async def entailment(self, pairs: Sequence[tuple[str, str]]) -> list[float]: ...


@dataclass(frozen=True)
class SentenceGiven:
    """A sentence of a passage found, as given to the answering model: its text word for word, the source of its
    passage, and the reranking model's score of it against the question."""

    text: str
    source: ChatSource
    score: float


async def sentences_given(
    reranking: Reranking, question: str, passages: Sequence[Passage], sources: Sequence[ChatSource], count: int
) -> list[SentenceGiven]:
    """The `count` sentences of `passages` (each with its source in `sources`) that the reranking model scores best
    against `question`, best first, so that the first is quote number 1. A sentence found twice, as in the overlap of
    two passages, counts once, with the passage it was first found in. Raises what reaching the reranking model raises
    (`tei.ModelUnreachable`)."""
    found: dict[str, ChatSource] = {}
    for passage, source in zip(passages, sources):
        for text in sentences(passage.text):
            found.setdefault(text, source)
    if not found:
        return []
    texts = list(found)
    scores = await reranking.scores(question, texts)
    best = sorted(range(len(texts)), key=lambda i: -scores[i])[:count]
    return [SentenceGiven(texts[i], found[texts[i]], scores[i]) for i in best]


def quote(given: SentenceGiven, number: int) -> ChatSource:
    """The quote of quote number `number`: the source of its passage holding its own verbatim text."""
    return given.source.model_copy(update={"number": number, "content": given.text})


@dataclass
class Part:
    """A part of the answer as the asker gets it, with its quotes the answer had not shown before it: a verified
    sentence and its quote numbers, or a removed sentence, whose text and quote numbers never reach the asker and whose
    quotes stand alone (GLOSSARY "Removed sentence"), or likewise a sentence left unchecked, the checking model being
    unreachable."""

    kind: Literal["verified", "removed", "unchecked"]
    text: str
    quote_numbers: list[int]
    quotes: list[ChatSource]

    def stored(self) -> dict:
        """The part as the answer keeps it; a removed or unchecked sentence keeps only its quotes."""
        quotes = [q.model_dump(mode="json") for q in self.quotes]
        if self.kind != "verified":
            return {"kind": self.kind, "quotes": quotes}
        return {"kind": self.kind, "text": self.text, "quote_numbers": self.quote_numbers, "quotes": quotes}


@dataclass(frozen=True)
class Removal:
    """Why a sentence was removed: `reason` "number" (the number rule), "checking" (the checking model, with the
    entailment `probability` it gave) or "unchecked" (the checking model could not be reached)."""

    reason: Literal["number", "checking", "unchecked"]
    probability: float | None = None


def number_rule(sentence: str, quotes: Sequence[str]) -> Removal | None:
    """The number rule (docs/adr/0023, step 2): every word holding a digit in `sentence`, a word as word search defines
    it, must stand in the text of its `quotes` joined; a removal with reason "number" otherwise."""
    held = set(words(" ".join(quotes)))
    if any(any(c.isdigit() for c in word) and word not in held for word in words(sentence)):
        return Removal("number")
    return None


@dataclass
class Answer:
    """The answer the answering model writes, built part by part from the `given` sentences as its text arrives
    (`add`, then `end`). What came of it: `parts`, the quotes `shown` in order (those of removed sentences too), the
    `invented` quote numbers, those matching no sentence given, in order and each once, and the `removed` sentences,
    each with its quote numbers and why it was removed. A sentence that passes the number rule is checked by
    `checking`, the checking model, against `checking_limit`; none is checked without it. Once the checking model cannot
    be reached, no sentence of the answer after it is shown, only its quotes (`unchecked`)."""

    given: list[SentenceGiven]
    checking: Checking | None = None
    checking_limit: float = 0.0
    unchecked: bool = False
    parts: list[Part] = field(default_factory=list)
    shown: list[ChatSource] = field(default_factory=list)
    invented: list[int] = field(default_factory=list)
    removed: list[tuple[Part, Removal]] = field(default_factory=list)
    _held: str = ""

    async def add(self, text: str) -> list[Part]:
        """The parts whose sentences `text`, the next of the answer, completed."""
        self._held += text
        whole, self._held = complete_sentences(self._held)
        return await self._judged(whole)

    async def end(self) -> list[Part]:
        """The parts of what was held back once the answer has ended."""
        whole, self._held = complete_sentences(self._held, final=True)
        return await self._judged(whole)

    @property
    def content(self) -> str:
        """The answer as the chat session keeps it to read and to give again: its verified sentences joined."""
        return " ".join(part.text for part in self.parts if part.kind == "verified")

    def kept_in(self, record: QuestionRecord) -> None:
        """What the question `record` keeps of the answer: the quotes shown, the invented quote numbers and the
        removed sentences."""
        record.named = [q.number for q in self.shown]
        record.invented = list(self.invented)
        record.removed = [
            {
                "text": part.text,
                "quote_numbers": part.quote_numbers,
                "reason": removal.reason,
                "probability": removal.probability,
            }
            for part, removal in self.removed
        ]
        record.quotes = [
            {
                "number": q.number,
                "text": q.content,
                "version_id": q.version_id and str(q.version_id),
                "page_id": str(q.page_id),
                "attachment_id": q.attachment_id and str(q.attachment_id),
            }
            for q in self.shown
        ]

    async def _judged(self, whole: list[str]) -> list[Part]:
        parts = []
        for sentence in whole:
            if part := await self._part(sentence):
                self.parts.append(part)
                parts.append(part)
        return parts

    async def _part(self, sentence: str) -> Part | None:
        named, invented = quote_numbers(sentence, len(self.given))
        self.invented += [n for n in invented if n not in self.invented]
        if not named:
            return None  # names no quote: dropped, and not a removed sentence
        text = without_quote_numbers(sentence)
        shown = {q.number for q in self.shown}
        new = [quote(self.given[n - 1], n) for n in named if n not in shown]
        self.shown += new
        removal = await self._removal(text, [self.given[n - 1].text for n in named])
        if removal is None:
            return Part("verified", text, named, new)
        part = Part("unchecked" if removal.reason == "unchecked" else "removed", text, named, new)
        self.removed.append((part, removal))
        if part.kind == "removed" and not new:
            return None  # its quotes were all shown already: nothing of it is left to show, not even its note
        return part

    async def _removal(self, text: str, quotes: list[str]) -> Removal | None:
        """Why the sentence `text` naming `quotes` (in the order it names them) is removed; None if it is verified.
        The number rule first; the checking model is asked of what passes it (docs/adr/0023, step 3). Once the checking
        model could not be reached, every later sentence is unchecked, whatever the number rule says of it."""
        if self.unchecked:
            return Removal("unchecked")
        if removal := number_rule(text, quotes):
            return removal
        if self.checking is None:
            return None
        try:
            [probability] = await self.checking.entailment([(" ".join(quotes), text)])
        except ModelUnreachable:
            logger.warning("The checking model cannot be reached: the answer is given as its quotes alone")
            self.unchecked = True
            return Removal("unchecked")
        return Removal("checking", probability) if probability < self.checking_limit else None
