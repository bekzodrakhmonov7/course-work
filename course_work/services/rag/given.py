"""What the answering model is given for one question: the question as searched, the passages found and the sentences
given, with their quote numbers and scores (docs/adr/0022, docs/adr/0023; GLOSSARY "Passage", "Quote number",
"Reranking model").

The one place that knows it. The answer is built on it (`answering`), the wiki filling the numbers from its wiki-wide
settings; the evaluation's rebuild of the sentences given and the script that measures the relevance limit ask it too,
so none of them repeats its steps, and a change of what the answering model is given is a change here alone.

It is asked with plain values: the question as asked, the asker's earlier questions of the chat session, the hub, who
asks and in which chat session where there is one, the numbers (`Numbers`), and how many sentences survive the cut of
the prompt's limit, which the caller alone can know. Its steps, in order: the question as searched; one search of the
hub, whose passages are those found (`searched`); the passages cut into sentences, each scored by the reranking model
against the question as searched, the best given and numbered from 1 in order of score, their numbers the quote
numbers (`Searched.given`); the cut (`Given.within`). `given_for` is all of them at once.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Mapping, Protocol, Sequence
from uuid import UUID

from course_work.services.assistant_settings import SENTENCES_GIVEN
from course_work.services.search_index import Found, Passage, SearchIndex

from .sentences import sentences


class Reranking(Protocol):
    async def scores(self, query: str, texts: Sequence[str]) -> list[float]: ...


@dataclass(frozen=True)
class Numbers:
    """The numbers that shape what the answering model is given, each a wiki-wide setting of the assistant: today only
    how many sentences are given. Left out, each is the wiki's default."""

    sentences_given: int = SENTENCES_GIVEN

    @classmethod
    def of(cls, settings: Mapping[str, int]) -> Numbers:
        """The numbers as `settings`, the assistant's wiki-wide settings in force, hold them."""
        return cls(sentences_given=settings["sentences_given"])


@dataclass(frozen=True)
class Sentence:
    """A sentence given to the answering model: its quote number, its text word for word, the passage found it was cut
    from, and the reranking model's score of it against the question as searched.

    Today the quote number is the sentence's place among `Given.sentences`, the first being 1, before the cut of the
    prompt's limit and after it. The prompt (`ai_retrieval.stream_answer`) and the answer's checks (`quotes.Answer`)
    are handed the sentences in that order and number them by their place, so the three agree as long as that holds:
    a change after which a sentence's number is no longer its place hands `number` on to both."""

    number: int
    text: str
    passage: Passage
    score: float


@dataclass(frozen=True)
class Given:
    """What the answering model is given for one question: the question as searched, the passages `found` for it, best
    first, and the `sentences` given in the order of their quote numbers, the first being quote number 1. `best_score`
    is the score the relevance limit reads: that of the best sentence the reranking model scored, None when the
    passages found held no sentence at all."""

    question_as_searched: str
    found: Found
    sentences: list[Sentence]
    best_score: float | None

    @property
    def scores(self) -> list[float]:
        """The scores a question record keeps: those of the sentences given, in the order of their quote numbers."""
        return [sentence.score for sentence in self.sentences]

    @property
    def passages_kept(self) -> list[Passage]:
        """The passages a question record keeps once the answering model was asked: of those found, the ones a sentence
        given was cut from, best first."""
        given_from = {sentence.passage.id for sentence in self.sentences}
        return [passage for passage in self.found if passage.id in given_from]

    def within(self, surviving: int) -> Given:
        """The same after the cut of the prompt's limit, which `surviving` of the sentences survive: the worst are left
        out, so every sentence left keeps its quote number."""
        return replace(self, sentences=self.sentences[:surviving])


@dataclass(frozen=True)
class Searched:
    """A question once searched, before the reranking model is asked: the question as searched and the passages
    `found` for it, best first."""

    question_as_searched: str
    found: Found
    numbers: Numbers

    async def given(self, reranking: Reranking) -> Given:
        """What the answering model is given, before any cut of the prompt's limit: the sentences of the passages found
        that `reranking`, the reranking model, scores best against the question as searched, as many as the numbers
        say, best first. A sentence found twice, as in the overlap of two passages, counts once, with the passage it
        was first found in. Raises what reaching the reranking model raises (`tei.ModelUnreachable`)."""
        cut_from: dict[str, Passage] = {}
        for passage in self.found:
            for text in sentences(passage.text):
                cut_from.setdefault(text, passage)
        if not cut_from:
            return Given(self.question_as_searched, self.found, [], None)
        texts = list(cut_from)
        scores = await reranking.scores(self.question_as_searched, texts)
        best = sorted(range(len(texts)), key=lambda i: -scores[i])[: self.numbers.sentences_given]
        given = [Sentence(number, texts[i], cut_from[texts[i]], scores[i]) for number, i in enumerate(best, 1)]
        return Given(self.question_as_searched, self.found, given, given[0].score)


def _as_searched(question: str, earlier_questions: Sequence[str]) -> str:
    """The question as searched, the text the search and the reranking model are given: the question as asked, for a
    first and for a later question alike. The earlier questions change nothing yet."""
    return question


async def searched(
    search_index: SearchIndex,
    *,
    question: str,
    earlier_questions: Sequence[str],
    hub: UUID,
    asker: UUID | None = None,
    chat_session: UUID | None = None,
    numbers: Numbers,
) -> Searched:
    """Search `hub` for `question`, asked after the asker's `earlier_questions` of its chat session, oldest first.

    The passages found are what the search index gives for the question as searched: the best of the search by meaning
    and the word search joined, with what each held before the joining (`SearchIndex.search`).

    Access is the caller's to decide: the search index looks in the hub it is told to (docs/adr/0002), and itself
    leaves out an archived hub's passages, a deleted page's and those of versions no longer current (FR-10). Every
    search made here is told who asks, `asker`, and in which chat session, `chat_session`, where there is one (SR-04):
    the database's rules then give the passages of that chat session's hub alone, even should `hub` be another.
    """
    as_searched = _as_searched(question, earlier_questions)
    found = await search_index.search(as_searched, [hub], asker=asker, chat_session=chat_session)
    return Searched(as_searched, found, numbers)


async def given_for(
    search_index: SearchIndex,
    reranking: Reranking,
    *,
    question: str,
    earlier_questions: Sequence[str],
    hub: UUID,
    asker: UUID | None = None,
    chat_session: UUID | None = None,
    numbers: Numbers,
    surviving: int | None = None,
) -> Given:
    """What the answering model is given for `question` (`searched`, then `Searched.given`): after the cut of the
    prompt's limit when `surviving`, the number of sentences that survived it, is told, before any cut otherwise."""
    found = await searched(
        search_index,
        question=question,
        earlier_questions=earlier_questions,
        hub=hub,
        asker=asker,
        chat_session=chat_session,
        numbers=numbers,
    )
    given = await found.given(reranking)
    return given if surviving is None else given.within(surviving)
