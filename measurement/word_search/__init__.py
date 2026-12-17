"""Measures how often the right passage reaches the assistant, with and without word search.

Run by hand, with the embedding model it names (`EMBEDDING_MODEL` of `PROVIDER`), whatever the wiki is configured with:

    uv run python -m measurement.word_search

It creates the scratch database `word_search_measurement` on the Postgres of
WIKI_DATABASE_URL, loads the documents of `corpus/` into one hub of it through
the search index, asks every question of `questions.toml` in three variants
(meaning only with 5 passages, meaning only with 8, both searches joined with 8)
and prints the share of questions whose expected passage was among those
returned, overall and per kind of question, and the questions each variant
missed. The scratch database is dropped at the end; the working database is
never touched.

A question names its expected passage by document and text: the passage of that
document that holds the text. Passage ids change with every indexing, so they
are worked out anew on every run.
"""

from __future__ import annotations

import asyncio
import re
import sys
import tomllib
from collections import defaultdict
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from course_work.config import get_settings
from course_work.database import Base
from course_work.models import Hub, Page, PageChunk, PageVersion, WikiSettings
from course_work.services.ai.factory import InstallationUse, Use, build_client
from course_work.services.ai import registry
from course_work.services.ai.model_giver import ModelGiver
from course_work.services.ai.providers import Model, Provider
from course_work.services.indexing_settings import INDEXING_SETTINGS, PassageSize
from course_work.services.search_index import DoclingExtractor, SearchIndex, words

HERE = Path(__file__).parent

# The model the measurement is made with, named here so that its numbers say what made them: BGE-M3 on the local
# model runtime of the development setup.
EMBEDDING_MODEL = Model("bge-m3", "embedding", dimensions=1024, default=True)
PROVIDER = Provider(
    name="ollama",
    kind="ollama",
    address="http://127.0.0.1:11434",
    location="on_premises",
    models=(EMBEDDING_MODEL,),
)
# The installation's reranking model and checking model, at the two TEI services of the development setup, without
# which no question is answered (docs/adr/0023).
TEI_PROVIDERS = (
    Provider(
        name="reranking",
        kind="tei",
        address="http://127.0.0.1:8081",
        location="on_premises",
        models=(Model("BAAI/bge-reranker-v2-m3", "reranking", default=True, limit=0.5),),
    ),
    Provider(
        name="checking",
        kind="tei",
        address="http://127.0.0.1:8082",
        location="on_premises",
        models=(
            Model("MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7", "verification", default=True, limit=0.5),
        ),
    ),
)
SCRATCH_DATABASE = "word_search_measurement"
KINDS = ("code", "abbreviation", "meaning")
VARIANTS = ("meaning, 5", "meaning, 8", "both, 8")


class Unusable(Exception):
    """The corpus or the questions cannot be measured as they are; the message says why."""


@dataclass(frozen=True)
class Question:
    kind: str  # one of KINDS
    language: str  # "en" or "lt"
    question: str
    document: str  # the corpus file the expected passage is in, without ".html"
    text: str  # words the expected passage holds, and no other passage of that document


QUOTA_WAIT_SECONDS = 60  # free tiers count requests per minute (Gemini: 100), and the corpus alone is ~90


class CachingQuotaWaitingEmbedding:
    """The embedding model, asked once per question and asked again after a minute when its quota is spent.

    The three variants of a question get the same vector, so they differ only in what the search does with it.
    """

    def __init__(self, model):
        self._model = model
        self._queries: dict[str, list[float]] = {}

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        return await self._patiently(self._model.aembed_documents, texts)

    async def aembed_query(self, text: str) -> list[float]:
        if text not in self._queries:
            self._queries[text] = await self._patiently(self._model.aembed_query, text)
        return self._queries[text]

    async def _patiently(self, ask, argument):
        for _ in range(5):
            try:
                return await ask(argument)
            except Exception as error:
                if "429" not in str(error):
                    raise
                print(f"The embedding provider's quota is spent; asking again in {QUOTA_WAIT_SECONDS} s")
                await asyncio.sleep(QUOTA_WAIT_SECONDS)
        return await ask(argument)


def load_questions() -> list[Question]:
    with (HERE / "questions.toml").open("rb") as file:
        return [Question(**question) for question in tomllib.load(file)["questions"]]


def load_corpus() -> dict[str, tuple[str, str]]:
    """Every document of the corpus: its name (the file's, without ".html") -> (title, HTML)."""
    documents = {}
    for path in sorted((HERE / "corpus").glob("*.html")):
        html = path.read_text(encoding="utf-8")
        documents[path.stem] = (re.search(r"<h1>(.*?)</h1>", html).group(1), html)
    return documents


def the_passage_holding(text: str, passages: dict) -> object:
    """The key of the one passage in `passages` (key -> passage text) that holds every word of `text`.

    Only the words count: the extractor changes dashes, line breaks and list marks.
    """
    holding = [key for key, passage in passages.items() if set(words(text)) <= set(words(passage))]
    if len(holding) != 1:
        raise Unusable(f"{len(holding) or 'no'} passages hold {text!r}")
    return holding[0]


def report(results: list[tuple[Question, dict[str, bool]]]) -> str:
    """The share of questions each variant found the expected passage for, overall and per kind, then the misses."""

    def row(label: str, rows: list) -> str:
        cells = []
        for variant in VARIANTS:
            found = sum(hits[variant] for _, hits in rows)
            cells.append(f"{found}/{len(rows)} {round(100 * found / len(rows)):3d}%".ljust(14))
        return (f"{label} ({len(rows)})".ljust(21) + "".join(cells)).rstrip()

    lines = [(" " * 21 + "".join(variant.ljust(14) for variant in VARIANTS)).rstrip(), row("all", results)]
    for kind in KINDS:
        if of_kind := [result for result in results if result[0].kind == kind]:
            lines.append(row(kind, of_kind))
    lines.append("")
    for variant in VARIANTS:
        lines.append(f"Missed by {variant}:")
        lines += [f"  [{q.kind}] {q.question}" for q, hits in results if not hits[variant]]
    return "\n".join(lines)


def with_relevance_limit(limit: float | None) -> tuple[Provider, ...]:
    """`TEI_PROVIDERS`, the reranking model's relevance limit being `limit`; None for none (a limit of 0, below which
    no score lies)."""

    def limited(model: Model) -> Model:
        return replace(model, limit=limit or 0.0) if model.purpose == "reranking" else model

    return tuple(replace(p, models=tuple(map(limited, p.models))) for p in TEI_PROVIDERS)


@asynccontextmanager
async def indexed_corpus(
    model,
    database: str,
    *,
    provider: Provider = PROVIDER,
    answering=None,
    documents=None,
    storage=None,
    relevance_limit: float | None = None,
    passage_size: PassageSize = PassageSize(),
):
    """The corpus as one hub, indexed with `model`, in the scratch database `database` made here and dropped after.

    `documents` (name -> (title, HTML)) are loaded in place of the corpus, and `storage` holds the bytes of any
    attachment the caller adds.

    The hub's models are the defaults of `provider`: `model` is its embedding model's client, `answering` its answering
    model's, if any. The reranking model has the relevance limit `relevance_limit`; None for none, so that no question
    ends before the answering model. The corpus is cut into passages of `passage_size`. Yields the search index, the module that gives the hub's models, the database's
    session factory, the hub and the corpus documents as its pages (by name).
    """
    # As the superuser: it makes and drops a database of its own, built from the models, not the migrations, so no
    # database account's rules hold in it. A measurement is not a test of the rules (tests/test_database_accounts.py).
    server = make_url(get_settings().url_of("superuser"))
    admin = create_async_engine(server.set(database="postgres"), isolation_level="AUTOCOMMIT")
    async with admin.connect() as connection:
        # Left behind only by a run that was killed.
        await connection.execute(text(f'DROP DATABASE IF EXISTS "{database}"'))
        await connection.execute(text(f'CREATE DATABASE "{database}"'))
    engine = create_async_engine(server.set(database=database))
    try:
        async with engine.begin() as connection:
            await connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await connection.run_sync(Base.metadata.create_all)
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        # The measurements never scan.
        def build(given: Provider, name: str, use):
            if isinstance(use, InstallationUse):
                return build_client(given, name, use)
            return model if use is Use.embedding else answering

        # The registry of the measurement's own database (docs/adr/0027).
        data_keys = get_settings().required_data_keys()
        async with sessions() as session:
            await registry.register(session, (provider, *with_relevance_limit(relevance_limit)), data_keys)
            # The wiki-wide setting of the measurement's own database.
            await session.merge(
                WikiSettings(
                    id=1,
                    **INDEXING_SETTINGS.defaults
                    | {"passage_size_tokens": passage_size.tokens, "passage_overlap_tokens": passage_size.overlap},
                )
            )
            await session.commit()
        model_giver = ModelGiver(sessions, data_keys=data_keys, build=build)
        await model_giver.refresh()
        index = SearchIndex(
            session_factory=sessions, extractor=DoclingExtractor(), model_giver=model_giver, storage=storage
        )
        hub, pages = await _load_corpus(sessions, index, load_corpus() if documents is None else documents)
        yield index, model_giver, sessions, hub, pages
    finally:
        await engine.dispose()
        async with admin.connect() as connection:
            await connection.execute(text(f'DROP DATABASE IF EXISTS "{database}"'))
        await admin.dispose()


async def _load_corpus(
    sessions, index: SearchIndex, documents: dict[str, tuple[str, str]]
) -> tuple[Hub, dict[str, Page]]:
    async with sessions() as session:
        hub = Hub(name="Measuring word search")
        session.add(hub)
        await session.flush()
        pages = {
            name: Page(hub_id=hub.id, title=title, content=html) for name, (title, html) in documents.items()
        }
        session.add_all(pages.values())
        await session.flush()
        versions = {
            name: PageVersion(
                page_id=page.id, version_number=1, title=page.title, content=page.content, is_latest=True
            )
            for name, page in pages.items()
        }
        session.add_all(versions.values())
        await session.commit()
    for name, version in versions.items():
        # Made current as the indexing worker makes a saved page's version current, with no content scan.
        outcome = await index.make_current(version.id)
        if outcome.status != "indexed":
            raise Unusable(f"the document {name} could not be indexed ({outcome.reason or outcome.status})")
    return hub, pages


async def _measure(model, questions: list[Question]) -> list[tuple[Question, dict[str, bool]]]:
    """Ask `questions` over the corpus in a scratch database made for this run and dropped after it."""
    async with indexed_corpus(model, SCRATCH_DATABASE) as (index, _, sessions, hub, pages):
        return await _ask(index, sessions, hub, pages, questions)


async def expected_passages(sessions, pages: dict[str, Page], questions: list[Question]) -> list[UUID]:
    """The id of the expected passage of each of `questions`, in their order, over the corpus loaded as `pages`."""
    passages_of = defaultdict(dict)
    async with sessions() as session:
        for passage_id, page_id, content in await session.execute(
            select(PageChunk.id, PageChunk.page_id, PageChunk.content)
        ):
            passages_of[page_id][passage_id] = content
    print(f"{sum(map(len, passages_of.values()))} passages in {len(pages)} documents, {len(questions)} questions")

    expected = []
    for question in questions:
        if question.document not in pages:
            raise Unusable(f"the corpus has no document {question.document}")
        try:
            expected.append(the_passage_holding(question.text, passages_of[pages[question.document].id]))
        except Unusable as unusable:
            raise Unusable(f"in the document {question.document}, {unusable}") from None
    return expected


async def _ask(index, sessions, hub, pages, questions: list[Question]) -> list[tuple[Question, dict[str, bool]]]:
    results = []
    for question, expected in zip(questions, await expected_passages(sessions, pages, questions), strict=True):
        returned = {
            "meaning, 5": await index.meaning_search(question.question, [hub.id], 5),
            "meaning, 8": await index.meaning_search(question.question, [hub.id], 8),
            "both, 8": await index.search(question.question, [hub.id]),
        }
        results.append((question, {variant: expected in {p.id for p in found} for variant, found in returned.items()}))
    return results


def embedding_model() -> CachingQuotaWaitingEmbedding:
    """The embedding model the measurements are made with, once the terminal is told which."""
    print(f"Embedding model: {EMBEDDING_MODEL.name} of {PROVIDER.name} at {PROVIDER.address}")
    return CachingQuotaWaitingEmbedding(build_client(PROVIDER, EMBEDDING_MODEL.name, Use.embedding))


def main() -> int:
    """Run the measurement in this terminal. Returns the process's exit status."""
    model = embedding_model()
    try:
        results = asyncio.run(_measure(model, load_questions()))
    except Unusable as unusable:
        print(f"Nothing was measured: {unusable}.", file=sys.stderr)
        return 1
    print(report(results))
    return 0
