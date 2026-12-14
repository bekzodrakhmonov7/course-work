"""What the answering model is given for one question: the question as searched, the passages found and the sentences
given, with their quote numbers and scores (docs/adr/0022, docs/adr/0023; GLOSSARY "Passage", "Quote number",
"Reranking model"; spec "complex questions", candidate 4).

The one place that knows it. The answer is built on it (`answering`), the wiki filling the numbers from its wiki-wide
settings; the evaluation's rebuild of the sentences given and the script that measures the relevance limit ask it too,
so none of them repeats its steps, and a change of what the answering model is given is a change here alone.

It is asked with plain values: the question as asked, the asker's earlier questions of the chat session, the hub, who
asks and in which chat session where there is one, the numbers (`Numbers`), and how many sentences survive the cut of
the prompt's limit, which the caller alone can know. Its steps, in order: the question as searched; one search of the
hub, whose passages are those found (`searched`); the passages cut into sentences, each scored by the reranking model
against the question as searched; the best of them chosen, each given with its neighbours, the sentences next to it in
its passage; all of them grouped by page or attachment and passage in the order of reading and numbered from 1 in that
order, their numbers the quote numbers (`Searched.given`); the cut (`Given.within`), after which they are numbered
anew. `given_for` is all of them at once.

Contradicts docs/adr/0023, "The best ten by the reranking model are given to the answering model, numbered as quote
numbers": more may be given, some as neighbours and not for their score, and the numbers follow the order of reading.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Literal, Mapping, Protocol, Sequence
from uuid import UUID

from course_work.services.assistant_settings import NEIGHBOURS_EACH_SIDE, SENTENCES_GIVEN
from course_work.services.indexing_settings import PASSAGE_OVERLAP_TOKENS
from course_work.services.search_index import Found, Passage, SearchIndex

from .sentences import sentences

# How a sentence is given: chosen, one of the best by the reranking model's score, or a neighbour of a chosen one.
GivenAs = Literal["chosen", "neighbour"]
CHOSEN: GivenAs = "chosen"
NEIGHBOUR: GivenAs = "neighbour"


class Reranking(Protocol):
    async def scores(self, query: str, texts: Sequence[str]) -> list[float]: ...


@dataclass(frozen=True)
class Numbers:
    """The numbers that shape what the answering model is given, each a wiki-wide setting: of the assistant, how many
    sentences are chosen (its setting "sentences given") and how many neighbours to each side are given with each; of
    indexing, the passage overlap in tokens, since while it is not 0 a passage after the first of its page's text or
    attachment may begin with the cut tail of the one before. The overlap is the one in force when the question is
    asked, which is the one the passages were cut with only once the search index was rebuilt after its last change.
    Left out, each is the wiki's default."""

    sentences_given: int = SENTENCES_GIVEN
    neighbours_each_side: int = NEIGHBOURS_EACH_SIDE
    passage_overlap: int = PASSAGE_OVERLAP_TOKENS

    @classmethod
    def of(cls, assistant: Mapping[str, int], indexing: Mapping[str, int]) -> Numbers:
        """The numbers as the wiki-wide settings in force hold them: `assistant`, the assistant's, and `indexing`,
        those of indexing."""
        return cls(
            sentences_given=assistant["sentences_given"],
            neighbours_each_side=assistant["neighbours_each_side"],
            passage_overlap=indexing["passage_overlap_tokens"],
        )


@dataclass(frozen=True)
class Sentence:
    """A sentence given to the answering model: its quote number, its text word for word, the passage found it was cut
    from, the reranking model's score of it against the question as searched, and how it is given (`given_as`): chosen
    for its score, or as a neighbour of a chosen sentence.

    The quote number is the sentence's place among `Given.sentences`, the first being 1: its place in the order of
    reading, counted after the cut of the prompt's limit. The prompt (`ai_retrieval.stream_answer`) and the answer's
    checks (`quotes.Answer`) are handed the sentences in that order, so the number is the same to the answering model,
    to the asker and in the question record."""

    number: int
    text: str
    passage: Passage
    score: float
    given_as: GivenAs

    @property
    def page_or_attachment(self) -> tuple[UUID, UUID | None]:
        """What the sentence is read in, the group it is given in: its page's text, or one attachment of its page."""
        return _page_or_attachment(self.passage)


def _page_or_attachment(passage: Passage) -> tuple[UUID, UUID | None]:
    return passage.page_id, passage.attachment_id


@dataclass(frozen=True)
class _Scored:
    """Every sentence of the passages found, each once, as the reranking model scored it: what any cut of the sentences
    given is made from again. A sentence found twice, as in the overlap of two passages, stands as a chosen sentence
    with the passage it was first found in, at its first place there."""

    # The sentences of each passage found, by the passage's id, in the order they stand in it.
    cut: Mapping[UUID, Sequence[str]]
    # Of each sentence, the passage it stands with when chosen and its place among that passage's sentences, from 0.
    place: Mapping[str, tuple[Passage, int]]
    scores: Mapping[str, float]
    # Every sentence, best first; of two scored alike, the one found first.
    best_first: Sequence[str]
    # The place of each passage among those found, from 0.
    found_at: Mapping[UUID, int]
    numbers: Numbers

    def given(self, chosen: int) -> list[Sentence]:
        """The sentences given when the `chosen` best are chosen: they and their neighbours, each once, in the order of
        reading and numbered from 1 in it.

        A neighbour is one of the sentences next to a chosen one in the passage it stands with, as many to each side
        as the numbers say; while passages overlap, never the first sentence of a passage that is not the first of its
        page's text or attachment, which may be a cut tail. A neighbour is given in the passage of its chosen
        sentence, also when its text was first found in another passage, as in the overlap of two or on another page;
        needed by several chosen sentences, in the passage of the best of them. The order of reading: the page or
        attachment of the best sentence first, then that of the best sentence of another, and so on; within one, its
        passages as they follow one another, and within a passage its sentences."""
        beside = self.numbers.neighbours_each_side
        given_as: dict[str, GivenAs] = dict.fromkeys(self.best_first[:chosen], CHOSEN)
        # Where each sentence given stands: its passage and its place among that passage's sentences, from 0.
        stands = {text: self.place[text] for text in given_as}
        for text in self.best_first[:chosen]:
            passage, at = self.place[text]
            first = 1 if self.numbers.passage_overlap and passage.position else 0
            start = max(at - beside, first)
            for near_at, near in enumerate(self.cut[passage.id][start : at + beside + 1], start):
                if near not in given_as:
                    given_as[near], stands[near] = NEIGHBOUR, (passage, near_at)
        # A page or attachment stands where its best sentence given does among all the sentences scored.
        rank: dict[tuple[UUID, UUID | None], int] = {}
        for place, text in enumerate(self.best_first):
            if text in given_as:
                rank.setdefault(_page_or_attachment(stands[text][0]), place)

        def in_the_order_of_reading(text: str) -> tuple[int, int, int, int]:
            passage, at = stands[text]
            return rank[_page_or_attachment(passage)], passage.position, self.found_at[passage.id], at

        return [
            Sentence(number, text, stands[text][0], self.scores[text], given_as[text])
            for number, text in enumerate(sorted(given_as, key=in_the_order_of_reading), 1)
        ]


@dataclass(frozen=True)
class Given:
    """What the answering model is given for one question: the question as searched, the passages `found` for it, best
    first, and the `sentences` given in the order of their quote numbers, the first being quote number 1. `best_score`
    is the score the relevance limit reads: the best among all the sentences the reranking model scored, None when the
    passages found held no sentence at all."""

    question_as_searched: str
    found: Found
    sentences: list[Sentence]
    best_score: float | None
    # Every sentence scored, from which a cut is made again; None when the passages found held no sentence.
    _scored: _Scored | None = field(default=None, repr=False)

    @property
    def scores(self) -> list[float]:
        """The scores a question record keeps: those of the sentences given, in the order of their quote numbers."""
        return [sentence.score for sentence in self.sentences]

    @property
    def given_as(self) -> list[GivenAs]:
        """The marks a question record keeps: how each sentence given is given, chosen or neighbour, in the order of
        their quote numbers."""
        return [sentence.given_as for sentence in self.sentences]

    @property
    def passages_kept(self) -> list[Passage]:
        """The passages a question record keeps once the answering model was asked: of those found, the ones a sentence
        given was cut from, best first."""
        given_from = {sentence.passage.id for sentence in self.sentences}
        return [passage for passage in self.found if passage.id in given_from]

    def within(self, surviving: int) -> Given:
        """The same after the cut of the prompt's limit, which `surviving` of the sentences given survive: the worst
        chosen sentence is left out together with the neighbours no other chosen sentence needs, then the next worst,
        until no more than `surviving` are left. A sentence that was chosen stays, as a neighbour, where a chosen
        sentence left needs it. Those left are numbered anew, from 1 in the order of reading.

        The sentences given with fewer chosen are always among those given with more, so the number that survived
        says which cut was made: a question record, which keeps a score for each sentence given, tells it again."""
        sentences, chosen = self.sentences, self.given_as.count(CHOSEN)
        while len(sentences) > surviving:
            chosen -= 1
            sentences = self._scored.given(chosen)
        return replace(self, sentences=sentences)


@dataclass(frozen=True)
class Searched:
    """A question once searched, before the reranking model is asked: the question as searched and the passages
    `found` for it, best first."""

    question_as_searched: str
    found: Found
    numbers: Numbers

    async def given(self, reranking: Reranking) -> Given:
        """What the answering model is given, before any cut of the prompt's limit: of the sentences of the passages
        found, those `reranking`, the reranking model, scores best against the question as searched, as many as the
        numbers say, each with its neighbours (`_Scored.given`). A sentence found twice, as in the overlap of two
        passages, counts once: chosen, with the passage it was first found in; as a neighbour, with the passage of its
        chosen sentence. Raises what reaching the reranking model raises (`tei.ModelUnreachable`)."""
        cut: dict[UUID, list[str]] = {}
        place: dict[str, tuple[Passage, int]] = {}
        for passage in self.found:
            cut[passage.id] = sentences(passage.text)
            for at, text in enumerate(cut[passage.id]):
                place.setdefault(text, (passage, at))
        if not place:
            return Given(self.question_as_searched, self.found, [], None)
        texts = list(place)
        scores = dict(zip(texts, await reranking.scores(self.question_as_searched, texts)))
        best_first = sorted(texts, key=lambda text: -scores[text])
        found_at = {passage.id: at for at, passage in enumerate(self.found)}
        scored = _Scored(cut, place, scores, best_first, found_at, self.numbers)
        given = scored.given(self.numbers.sentences_given)
        return Given(self.question_as_searched, self.found, given, scores[best_first[0]], scored)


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
    prompt's limit when `surviving`, the number of sentences given that survived it, is told, before any cut
    otherwise."""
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
