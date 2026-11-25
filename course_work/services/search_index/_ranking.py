"""Passages, ranking them by nearness to a query vector, finding them by their words, and joining the two lists.

Both searches look only at the passages in the given hubs that record the query's
embedding model, by its provider and its name, and whose stored vector has the query vector's real length, so a
passage of another embedding model, even one of the same width, or of none recorded
is never found, and of a page's text and of an attachment only at the passages of its
current version (docs/adr/0005), so that both switch to a new version at the same
moment. The database ranks with pgvector: cosine distance, nearest first.
Passages of a deleted page, and of an archived hub, stay in the index but are never found: the query itself leaves
them out, whatever hubs it is given, so that a caller that fails to check the hub cannot reach them (FR-10).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any
from uuid import UUID

from pgvector import Vector
from sqlalchemy import Text, any_, cast, func, select, text, true
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer

from course_work.models import MAX_EMBEDDING_DIM, Attachment, ChunkSourceType, Hub, Page, PageChunk
from course_work.services.ai.model_giver import Choice
from course_work.services.ai.providers import Location


@dataclass(frozen=True)
class Passage:
    """A stretch of text from a page or an attachment, as returned by a search."""

    id: UUID
    page_id: UUID
    hub_id: UUID
    attachment_id: UUID | None
    page_version_id: UUID | None  # the page version a passage of a page's text came from
    attachment_version_id: UUID | None  # the attachment version a passage of an attachment came from
    source_type: str  # "page" or "attachment"
    position: int  # 0-based order within its page text or attachment
    text: str
    distance: float | None  # cosine distance to the question, 0 an exact match; None when found by words
    # Places counted from 1 in the list of each search; None when the passage was not in that list.
    meaning_place: int | None
    word_place: int | None

    def recorded(self) -> dict[str, Any]:
        """What a question record keeps of the passage: its id and position, the version it came from, its distance
        and its places, as JSON. Not its text."""
        return {
            "passage_id": str(self.id),
            "position": self.position,
            "page_version_id": str(self.page_version_id) if self.page_version_id else None,
            "attachment_version_id": str(self.attachment_version_id) if self.attachment_version_id else None,
            "distance": self.distance,
            "meaning_place": self.meaning_place,
            "word_place": self.word_place,
        }


class Found(list[Passage]):
    """The passages a search gives, best first, and beside them what the two searches found before the joining:
    the smallest distance of the meaning list (None when it was empty) and whether the word list held any passage,
    with the closeness limit of the embedding model that searched (None when it has none) and where its provider ran,
    which the question was sent to (None when no model was asked).
    """

    def __init__(
        self,
        passages: list[Passage],
        *,
        nearest: float | None,
        by_words: bool,
        closeness_limit: float | None = None,
        embedded_at: Location | None = None,
    ):
        super().__init__(passages)
        self.nearest = nearest
        self.by_words = by_words
        self.closeness_limit = closeness_limit
        self.embedded_at = embedded_at

    def beyond(self, closeness_limit: float | None) -> bool:
        """Whether the question ends "not found", unrelated, before any model reads it (docs/adr/0016): the nearest
        passage by meaning lies farther than `closeness_limit`, or there is none, and word search found nothing.
        Without a limit, never."""
        if closeness_limit is None or self.by_words:
            return False
        return self.nearest is None or self.nearest > closeness_limit


# A passage gets 1 / (PLACE_OFFSET + place) from each list it stands in.
PLACE_OFFSET = 60


def joined_by_place(by_meaning: list[Passage], by_words: list[Passage], limit: int) -> list[Passage]:
    """The `limit` best passages of both lists, best first; each list must be best first.

    The lists are joined by place, not by score, and weigh the same; the sums are
    sorted from the largest. Ties keep the order of the meaning list, then of the word list.
    """
    joined = {passage.id: passage for passage in by_meaning}
    for passage in by_words:
        found_by_meaning = joined.get(passage.id)
        joined[passage.id] = (
            replace(found_by_meaning, word_place=passage.word_place) if found_by_meaning else passage
        )

    def weight(passage: Passage) -> float:
        places = (passage.meaning_place, passage.word_place)
        return sum(1 / (PLACE_OFFSET + place) for place in places if place is not None)

    return sorted(joined.values(), key=weight, reverse=True)[:limit]


# A word is common in a hub, and finds nothing there, when more passages hold it than
# COMMON_FROM and they are more than 1 / COMMON_SHARE of the hub's passages. Without it a
# question's "at" or "per" fills the word list, and the passages it shares with the meaning
# list push out the nearest by meaning. Measured on measurement/word_search.
COMMON_FROM = 20
COMMON_SHARE = 5


async def nearest_passages(
    session: AsyncSession,
    hub_ids: list[UUID] | None,
    query_vector: list[float],
    dimension: int,
    model: Choice,
    limit: int,
) -> list[Passage]:
    """The `limit` passages of the embedding model `model`, by its provider and name, nearest to `query_vector` within `hub_ids`.

    `query_vector` is padded to the stored width; `dimension` is its real length. `hub_ids` None names no hub: only the
    database's rules keep a hub's passages apart (a setting for tests only, course_work/settings_for_tests.py).
    """
    rows = await _rank(session, hub_ids, query_vector, dimension, model, limit)
    return [
        _passage(row, distance=float(row.score), meaning_place=place, word_place=None)
        for place, row in enumerate(rows, start=1)
    ]


async def passages_holding_words(
    session: AsyncSession, hub_ids: list[UUID] | None, question_words: list[str], dimension: int, model: Choice, limit: int
) -> list[Passage]:
    """Up to `limit` passages within `hub_ids` holding at least one of `question_words`, best first.

    `dimension` and `model` are the real length of the query vector and its embedding model, as for
    `nearest_passages`. A passage weighs the sum of the rarity of the question's words it holds. A word's
    rarity in a hub is the BM25 idf, ln(1 + (N - n + 0.5) / (n + 0.5)), where N is the
    number of the hub's passages taking part in search, those of `model`, and n how many of them hold
    the word; it is always above 0. A word common in a hub (see COMMON_FROM) counts
    for nothing there, and a passage holding only such words is not found. Ties are
    broken by page, source and position, so the order is the same on every call.
    """
    live = (
        select(PageChunk.id, PageChunk.hub_id, PageChunk.words)
        .where(
            PageChunk.hub_id.in_(hub_ids) if hub_ids is not None else true(),
            PageChunk.hub_id.in_(select(Hub.id).where(Hub.archived_at.is_(None))),
            PageChunk.dimension == dimension,
            PageChunk.embedding_provider == model.provider,
            PageChunk.embedding_model == model.name,
            PageChunk.page_id.in_(select(Page.id).where(Page.deletion_id.is_(None))),
            PageChunk.page_version_id.in_(select(Page.current_version_id))
            | PageChunk.attachment_version_id.in_(select(Attachment.current_version_id)),
        )
        .cte("live")
    )
    hub_size = select(live.c.hub_id, func.count().label("passages")).group_by(live.c.hub_id).cte("hub_size")
    held = func.unnest(live.c.words).table_valued("word").render_derived()
    holding = (
        select(live.c.id, live.c.hub_id, held.c.word)
        .select_from(live.join(held, true()))
        .where(live.c.words.overlap(question_words), held.c.word == any_(cast(question_words, ARRAY(Text))))
        .cte("holding")
    )
    holders = func.count()
    rarity = (
        select(
            holding.c.hub_id,
            holding.c.word,
            func.ln(1 + (hub_size.c.passages - holders + 0.5) / (holders + 0.5)).label("rarity"),
        )
        .join(hub_size, hub_size.c.hub_id == holding.c.hub_id)
        .group_by(holding.c.hub_id, holding.c.word, hub_size.c.passages)
        .having((holders <= COMMON_FROM) | (holders * COMMON_SHARE <= hub_size.c.passages))
        .cte("rarity")
    )
    weight = (
        select(holding.c.id, func.sum(rarity.c.rarity).label("weight"))
        .join(rarity, (rarity.c.hub_id == holding.c.hub_id) & (rarity.c.word == holding.c.word))
        .group_by(holding.c.id)
        .subquery("weight")
    )
    found = await session.scalars(
        select(PageChunk)
        .options(defer(PageChunk.embedding))
        .join(weight, weight.c.id == PageChunk.id)
        .order_by(
            weight.c.weight.desc(),
            PageChunk.page_id,
            PageChunk.source_type,
            PageChunk.attachment_id,
            PageChunk.chunk_index,
            PageChunk.id,
        )
        .limit(limit)
    )
    return [
        _passage(row, distance=None, meaning_place=None, word_place=place) for place, row in enumerate(found, start=1)
    ]


def _passage(row: Any, **found: Any) -> Passage:
    """A row of page_chunks as a passage; `found` is its distance and its places in the two searches."""
    return Passage(
        id=row.id,
        page_id=row.page_id,
        hub_id=row.hub_id,
        attachment_id=row.attachment_id,
        page_version_id=row.page_version_id,
        attachment_version_id=row.attachment_version_id,
        source_type=ChunkSourceType(row.source_type).value,
        position=row.chunk_index,
        text=row.content,
        **found,
    )


async def _rank(
    session: AsyncSession, hub_ids: list[UUID] | None, query_vector: list[float], dimension: int, model: Choice, limit: int
) -> list[Any]:
    params: dict[str, Any] = {f"hub_{i}": str(hub_id) for i, hub_id in enumerate(hub_ids or [])}
    in_hubs = f"hub_id IN ({', '.join(f':{name}' for name in params)})" if hub_ids is not None else "TRUE"
    # The pgvector asyncpg codec is not registered, so the vector travels as
    # text. pgvector's own serializer turns numpy scalars, arrays and plain
    # lists alike into valid vector text ([v1,v2,...]).
    params["query_vec"] = Vector._to_db(query_vector, MAX_EMBEDDING_DIM)
    params["limit"] = limit
    params["dim"] = dimension
    params["provider"], params["model"] = model

    order = "embedding <=> :query_vec"

    def sql(order: str):
        return text(f"""
        SELECT
            id,
            page_id,
            hub_id,
            chunk_index,
            content,
            source_type,
            attachment_id,
            page_version_id,
            attachment_version_id,
            embedding <=> :query_vec AS score
        FROM page_chunks
        WHERE {in_hubs}
          AND hub_id IN (SELECT id FROM hubs WHERE archived_at IS NULL)
          AND dimension = :dim
          AND embedding_provider = :provider
          AND embedding_model = :model
          AND page_id IN (SELECT id FROM pages WHERE deletion_id IS NULL)
          AND (
              page_version_id IN (SELECT current_version_id FROM pages)
              OR attachment_version_id IN (SELECT current_version_id FROM attachments)
          )
        ORDER BY {order}
        LIMIT :limit
    """)

    # The HNSW index gives its nearest candidates first and the filters above drop the others' passages afterwards;
    # without iterative scan it stops after hnsw.ef_search (40) candidates, and a hub whose passages are not among
    # them would find nothing. With it, the index is walked on, in exact distance order, until `limit` passages pass
    # the filters, or it stops short at hnsw.max_scan_tuples (20000) or its memory. For this transaction only.
    await session.execute(text("SELECT set_config('hnsw.iterative_scan', 'strict_order', true)"))
    rows = list(await session.execute(sql(order), params))
    if len(rows) < limit:
        # Stopped short, or the hubs hold fewer passages: the exact answer, by every passage that passes the
        # filters. An order the index does not hold keeps it out.
        rows = list(await session.execute(sql(f"({order}) + 0"), params))
    return rows
