"""Test adapters for the seams behind the search index, the providers' models, attachment storage, the malware scanner
and email."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from langchain_core.embeddings import DeterministicFakeEmbedding
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.utils.function_calling import convert_to_openai_tool
import httpx
from pydantic import Field

from sqlalchemy import and_, delete, select, update

from course_work.config import get_settings
from course_work.models import RegisteredModel, RegisteredProvider
from course_work.services.ai import registry
from course_work.services.ai.factory import InstallationUse, Use
from course_work.services.ai.model_giver import ModelGiver
from course_work.services.ai.providers import load_providers
from course_work.services.ai.tei import ModelUnreachable
from course_work.services.indexing_settings import PassageSize
from course_work.services.mail import Email, MailError
from course_work.services.malware_scan import Flagged, NoVerdict
from course_work.services.mail_settings import MailServer
from course_work.services.search_index import ExtractionError, SearchIndex
from course_work.settings_for_tests import NONE


class FakeStorageService:
    """In-memory stand-in for attachment storage."""

    def __init__(self):
        self._files: dict[str, bytes] = {}
        self.downloads = 0
        self.fail_uploads = False
        self.fail_downloads = False
        self.fail_deletes = False

    def has(self, path: str) -> bool:
        return path in self._files

    @property
    def paths(self) -> list[str]:
        """Every path that has bytes under it now."""
        return list(self._files)

    async def upload_file(self, path: str, content: bytes) -> None:
        if self.fail_uploads:
            raise RuntimeError("Storage is unavailable")
        self._files[path] = content

    async def download_file(self, path: str) -> bytes:
        self.downloads += 1
        if self.fail_downloads or path not in self._files:
            raise RuntimeError("File not found")
        return self._files[path]

    async def delete_file(self, path: str) -> None:
        if self.fail_deletes:
            raise RuntimeError("Storage is unavailable")
        self._files.pop(path, None)


class FakeScanner:
    """A malware scanner that reports the bytes holding `marker`, under the name `SIGNATURE`, and passes every other.
    Set `unreachable` to give no verdict at all, as a scanner that is down does. `scanned` keeps what it was asked."""

    SIGNATURE = "Test.Malware-1"

    def __init__(self, marker: bytes = b"known malware"):
        self.marker = marker
        self.unreachable = False
        self.scanned: list[bytes] = []

    async def scan(self, data: bytes) -> None:
        if self.unreachable:
            raise NoVerdict("the malware scanner did not answer (ConnectionRefusedError)")
        self.scanned.append(data)
        if self.marker in data:
            raise Flagged(self.SIGNATURE)


class RecordingMailer:
    """Keeps every email in `sent` instead of sending it. Set `fail` to refuse them, as a dead mail server does.

    Given the mail server in force (`through`), it keeps that too, in `servers`: whom each email was sent from, and
    through what.
    """

    def __init__(self):
        self.sent: list[Email] = []
        self.servers: list[MailServer] = []
        self.fail = False

    async def send(self, email: Email) -> None:
        if self.fail:
            raise MailError("The mail server is unavailable")
        self.sent.append(email)

    def through(self, server: MailServer) -> "_RecordingThrough":
        return _RecordingThrough(self, server)


@dataclass
class _RecordingThrough:
    recorder: RecordingMailer
    server: MailServer

    async def send(self, email: Email) -> None:
        await self.recorder.send(email)
        self.recorder.servers.append(self.server)


class FakeProviderServices:
    """The providers' services as the network answers the wiki asking which models they serve: each lists `served`,
    in its kind's own way, or none answers while `unreachable`. `asked` holds each request: its address and headers."""

    def __init__(self):
        self.served: list[str] = []
        self.unreachable = False
        self.asked: list[httpx.Request] = []

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._answer)

    def _answer(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(request)
        if self.unreachable:
            raise httpx.ConnectError("connection refused", request=request)
        path = request.url.path
        if path.endswith("/api/tags"):
            return httpx.Response(200, json={"models": [{"name": name} for name in self.served]})
        if path.endswith("/info"):
            return httpx.Response(200, json={"model_id": self.served[0] if self.served else ""})
        if path.endswith("/models"):
            if "/v1beta/" in path:
                return httpx.Response(200, json={"models": [{"name": f"models/{name}"} for name in self.served]})
            return httpx.Response(200, json={"data": [{"id": name} for name in self.served]})
        return httpx.Response(404)


class Clock:
    """The time as the wiki reads it: 17 November 2026, 09:30 UTC until a test moves it with `pass_(hours=...)`.

    Calling it gives the moment invitation and reset links expire by;
    `timestamp` gives the same moment in seconds, as `Attachments` reads it.
    """

    def __init__(self) -> None:
        self.now = datetime(2026, 11, 17, 9, 30, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def timestamp(self) -> float:
        return self.now.timestamp()

    def pass_(self, **delta) -> None:
        self.now += timedelta(**delta)


class Deferred:
    """Stands in for FastAPI's `background_tasks.add_task`: collects work, runs it on request."""

    def __init__(self):
        self._tasks: list[tuple] = []

    def __call__(self, func, *args) -> None:
        self._tasks.append((func, args))

    @property
    def pending(self) -> int:
        return len(self._tasks)

    async def run(self) -> None:
        tasks, self._tasks = self._tasks, []
        for func, args in tasks:
            await func(*args)


class FakeExtractor:
    """Splits text on "|" instead of running Docling: "a|b" becomes two passages. A part longer than the passage size
    it is given, counted in words, is split further, each passage after the first beginning with the overlap's last
    words of the one before.

    Set `fail` to make every extraction raise, as Docling does on a broken file.
    """

    def __init__(self):
        self.fail = False
        # How many times the text of a page was extracted.
        self.pages_read = 0
        # How many times the text of an attachment's file was extracted.
        self.files_read = 0

    def html(self, html: str, size: PassageSize = PassageSize()) -> list[str]:
        self.pages_read += 1
        return self._split(html, size)

    def file(self, content: bytes, content_type: str, filename: str = "", size: PassageSize = PassageSize()) -> list[str]:
        self.files_read += 1
        # Reads text from any type it is handed: which types are searchable is the search index's to ask.
        # Docling never gives a NUL character, which a passage cannot hold; binary documents are full of them.
        return self._split(content.decode("utf-8", errors="replace").replace("\x00", ""), size)

    def _split(self, text: str, size: PassageSize) -> list[str]:
        if self.fail:
            raise ExtractionError("extraction failed")
        return [passage for part in text.split("|") if part.strip() for passage in _sized(part.strip(), size)]


def _sized(part: str, size: PassageSize) -> list[str]:
    """`part` as passages of at most `size.tokens` words, each after the first beginning with the last `size.overlap`
    words of the one before; as it is while it has no more words than that."""
    words = part.split()
    if len(words) <= size.tokens:
        return [part]
    step = size.tokens - size.overlap
    return [" ".join(words[start : start + size.tokens]) for start in range(0, len(words) - size.overlap, step)]


class FailingEmbedding(DeterministicFakeEmbedding):
    """An embedding provider that answers every request with a rate-limit error."""

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        raise RuntimeError("429 rate limit exceeded")


class UnreliableEmbedding(DeterministicFakeEmbedding):
    """The fake embedding model, unavailable while `fail` is set, as a model runtime that is down.

    `embedded` counts the requests to embed passages, answered or not.
    """

    fail: bool = False
    embedded: int = 0

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        self.embedded += 1
        if self.fail:
            raise ConnectionError("the model runtime is unavailable")
        return await super().aembed_documents(texts)


async def _once(model: Any, hook: str) -> None:
    """Await the coroutine function the fake `model` holds in `hook`, if any, and clear it: something that happens
    while a request is in flight, once."""
    if (meanwhile := getattr(model, hook)) is not None:
        setattr(model, hook, None)
        await meanwhile()


class FakeEmbedding(DeterministicFakeEmbedding):
    """The fake embedding model: `received` records every text it is given, passages and questions. Set `fail` to
    make it unavailable, as a model runtime that is down. Set `while_embedding` to a coroutine function to await it
    once, in the next request to embed passages, after the passages are received and before the answer: something that
    happens while the request is in flight. `while_embedding_a_question` is the same for the next question."""

    received: list[str] = Field(default_factory=list)
    fail: bool = False  # its error quotes what it was given, as a provider's may
    while_embedding: Any = None
    while_embedding_a_question: Any = None

    async def aembed_documents(self, texts: list[str]) -> list[list[float]]:
        self.received += texts
        await _once(self, "while_embedding")
        if self.fail:
            raise ConnectionError(f"the embedding model is unavailable for {texts!r}")
        return await super().aembed_documents(texts)

    async def aembed_query(self, text: str) -> list[float]:
        self.received.append(text)
        await _once(self, "while_embedding_a_question")
        if self.fail:
            raise ConnectionError(f"the embedding model is unavailable for {text!r}")
        return await super().aembed_query(text)


class FakeAnsweringModel(BaseChatModel):
    """The answering model: streams the tokens of `answer`, awaiting any step of it that is not text, as something
    that happens while the answer arrives. `received` records the text of every message it is given, the system
    message with the passages first. Set `fail` to make it unavailable, and `usage` to the tokens its provider reports
    once the answer has ended (by default it reports none).

    Asked for the content scan's verdict, in a fixed structure, it is answered by `scan`, which records the passages
    the scan asked about."""

    answer: list[Any] = Field(default_factory=lambda: ["Answer [1]."])
    received: list[str] = Field(default_factory=list)
    fail: bool = False
    scan: Any = None
    usage: dict | None = None

    @property
    def _llm_type(self) -> str:
        return "fake-answering-model"

    def bind_tools(self, tools, **kwargs):
        return self.scan.bind_tools(tools, **kwargs)

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        raise NotImplementedError("the answer is streamed")

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        self.received += [message.content for message in messages]
        if self.fail:
            # Quoting what it was sent, as a provider's error may.
            raise ConnectionError(f"the answering model is unavailable for {messages[-1].content!r}")
        for token in self.answer:
            if isinstance(token, str):
                yield ChatGenerationChunk(message=AIMessageChunk(content=token))
            else:
                await token()
        if self.usage:
            yield ChatGenerationChunk(message=AIMessageChunk(content="", usage_metadata=self.usage))


class FakeScanModel(BaseChatModel):
    """The content scan's model: a chat model asked about one passage at a time, the passage being its last message.

    It answers as a model answers in a fixed structure, with a call of the tool the structure is bound as, and LangChain
    reads the structure out of it. It flags each passage in `flags`, quoting the fragment given there, and passes every
    other. `asked` lists every passage it was asked about. Set `fail` to make it unreachable, or `answer` to what it
    answers in place of its verdict: a text, or the arguments of its tool call. Set `while_asked` to a coroutine
    function to await it once, in the next request, after the passage is received and before the answer.
    """

    flags: dict[str, str] = Field(default_factory=dict)
    fail: bool = False
    answer: str | dict | None = None
    asked: list[str] = Field(default_factory=list)
    while_asked: Any = None
    model_name: str = "fake-scan-model"
    _tool: str = "?"

    @property
    def _llm_type(self) -> str:
        return "fake-scan-model"

    def bind_tools(self, tools, **kwargs):
        [tool] = tools
        self._tool = convert_to_openai_tool(tool)["function"]["name"]
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        raise NotImplementedError("the worker asks the scan's model asynchronously")

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs) -> ChatResult:
        passage = messages[-1].content
        self.asked.append(passage)
        await _once(self, "while_asked")
        if self.fail:
            raise ConnectionError("the scan's model is unavailable")
        if isinstance(self.answer, str):
            message = AIMessage(content=self.answer)
        else:
            fragment = self.flags.get(passage)
            verdict = self.answer or {"holds_instructions": fragment is not None, "fragment": fragment}
            message = AIMessage(content="", tool_calls=[{"name": self._tool, "args": verdict, "id": "verdict"}])
        return ChatResult(generations=[ChatGeneration(message=message)])


def fake_embedding(size: int = 16) -> FakeEmbedding:
    """Equal text gets equal vectors, so a passage is the nearest match for its own text."""
    return FakeEmbedding(size=size)


PROVIDERS_FILE = Path(__file__).parent / "providers.toml"

# The reranking model and the checking model as a test's own configuration of providers registers them, without
# which the wiki does not start.
TEI_PROVIDERS = """
[[providers]]
name = "reranking"
kind = "tei"
address = "http://127.0.0.1:8081"
location = "on_premises"
models = [{ name = "fake-reranking", purpose = "reranking", default = true, limit = 0.5 }]

[[providers]]
name = "checking"
kind = "tei"
address = "http://127.0.0.1:8082"
location = "on_premises"
models = [{ name = "fake-checking", purpose = "verification", default = true, limit = 0.5 }]
"""



def cloud_provider(folder: Path, kind: str, model: str = "o3-mini", flags: str = "", name: str | None = None):
    """The provider of `kind` with its cloud answering model `model` (`flags` written on it), as providers.toml in
    `folder` registers it beside the on-premises provider "local"; the provider named `name`, that of `kind` by
    default."""
    (folder / "the.key").write_text("sk-test", encoding="utf-8")
    path = folder / "providers.toml"
    path.write_text(
        f"""
[[providers]]
name = "local"
kind = "ollama"
address = "http://127.0.0.1:11434"
location = "on_premises"
models = [
    {{ name = "local-answering", purpose = "answering", default = true }},
    {{ name = "bge-m3", purpose = "embedding", dimensions = 1024, default = true }},
]

[[providers]]
name = "{kind}"
kind = "{kind}"
location = "cloud"
key_file = "the.key"
models = [{{ name = "{model}", purpose = "answering"{flags} }}]
"""
        + TEI_PROVIDERS,
        encoding="utf-8",
    )
    [provider] = [p for p in load_providers(path) if p.name == (name or kind)]
    return provider


class FakeRerankingModel:
    """The reranking model: scores each text by `scores`, a table of text to score the test gives, and `otherwise`
    for a text the table lacks, whatever the query. Every (query, texts) asked is in `asked`. With `unreachable` set it
    cannot be reached, as a stopped service."""

    def __init__(self, scores: dict[str, float] | None = None, *, otherwise: float = 1.0):
        self.table = dict(scores or {})
        self.otherwise = otherwise
        self.unreachable = False
        self.asked: list[tuple[str, list[str]]] = []

    async def scores(self, query: str, texts) -> list[float]:
        if self.unreachable:
            raise ModelUnreachable("the reranking model is unavailable")
        self.asked.append((query, list(texts)))
        return [self.table.get(text, self.otherwise) for text in texts]


class FakeCheckingModel:
    """The checking model: answers each (premise, hypothesis) by `entailment`, a table of pairs to probability the
    test gives, and `otherwise` for a pair the table lacks. Every pair asked is in `asked`. With `unreachable` set it
    cannot be reached, as a stopped service."""

    def __init__(self, entailment: dict[tuple[str, str], float] | None = None, *, otherwise: float = 1.0):
        self.table = dict(entailment or {})
        self.otherwise = otherwise
        self.unreachable = False
        self.asked: list[tuple[str, str]] = []

    async def entailment(self, pairs) -> list[float]:
        if self.unreachable:
            raise ModelUnreachable("the checking model is unavailable")
        self.asked += pairs
        return [self.table.get(tuple(pair), self.otherwise) for pair in pairs]


class FakeProvider:
    """A registered provider's models as fakes: `answering` and `embedding`, and `scan`, what its answering model
    answers the content scan with."""

    def __init__(self, embedding=None, scan_verdicts=None):
        self.scan = scan_verdicts or FakeScanModel()
        self.answering = FakeAnsweringModel(scan=self.scan)
        self.embedding = embedding or fake_embedding()

    def model(self, use: Use):
        return {Use.answering: self.answering, Use.embedding: self.embedding}[use]

    @property
    def received(self) -> list[str]:
        """Every text any of its models was given."""
        return [*self.answering.received, *getattr(self.embedding, "received", []), *self.scan.asked]


class FakeProviders:
    """The fake registry: the providers of tests/providers.toml, which every test's database holds as imported
    (tests/conftest.py), "local" on-premises and "cloud", with fakes for their models (`local`, `cloud`), and the module
    that gives a model over them and the hubs of `sessions` (`model_giver`). A test may hand in the on-premises
    provider's embedding model and what its answering model answers the content scan with (`scan_verdicts`, a
    `FakeScanModel`). The installation's reranking and checking models are `reranking` and `checking`; a test may put
    others in their place. A test changes the registry in the database, as a system administrator would, with the
    methods below."""

    def __init__(self, sessions, *, embedding=None, scan_verdicts=None):
        self.local = FakeProvider(embedding, scan_verdicts)
        self.cloud = FakeProvider()
        self.reranking = FakeRerankingModel()
        self.checking = FakeCheckingModel()
        self._sessions = sessions
        fakes = {"local": self.local, "cloud": self.cloud}

        def build(provider, model, use):
            if use is InstallationUse.reranking:
                return self.reranking
            if use is InstallationUse.checking:
                return self.checking
            return fakes[provider.name].model(use)

        # The registry as the database holds it, until it is first read.
        self.model_giver = ModelGiver(
            sessions,
            data_keys=get_settings().required_data_keys(),
            build=build,
            providers=load_providers(PROVIDERS_FILE),
        )

    async def _change(self, *statements) -> None:
        async with self._sessions() as session:
            for statement in statements:
                await session.execute(statement)
            await session.commit()
        await self.model_giver.refresh()

    async def set_relevance_limit(self, limit: float) -> None:
        """As a system administrator setting `limit` as the relevance limit of the reranking model."""
        await self._replace_default_model("reranking", score_limit=limit)

    async def _replace_default_model(self, purpose: str, **changes) -> None:
        await self._change(
            update(RegisteredModel)
            .where(RegisteredModel.purpose == purpose, RegisteredModel.is_default)
            .values(**changes)
        )

    async def make_default_answering_model(self, provider: str, name: str) -> None:
        """As a system administrator naming the answering model `name` of `provider` the default answering model."""
        named = and_(RegisteredModel.name == name, RegisteredModel.provider_id == _provider_id(provider))
        await self._change(
            update(RegisteredModel).where(RegisteredModel.purpose == "answering").values(is_default=False),
            update(RegisteredModel).where(RegisteredModel.purpose == "answering", named).values(is_default=True),
        )

    async def register_model(self, provider: str, name: str, purpose: str, dimensions: int | None = None) -> None:
        """As a system administrator adding the model `name` for `purpose` to `provider`; it is served by the same fake
        as the provider's other model of its use."""
        await self._change(
            RegisteredModel.__table__.insert().values(
                provider_id=_provider_id(provider), name=name, purpose=purpose, dimensions=dimensions
            )
        )

    async def unregister(self, provider: str, name: str) -> None:
        """As a registry with the model `name` of `provider` no longer in it; `restore` brings it back."""
        await self._change(
            delete(RegisteredModel).where(
                RegisteredModel.name == name, RegisteredModel.provider_id == _provider_id(provider)
            )
        )

    async def restore(self) -> None:
        """As a registry with the models of tests/providers.toml again, as before `unregister` or a renaming."""
        await self._change(delete(RegisteredModel))
        async with self._sessions() as session:
            ids = dict((await session.execute(select(RegisteredProvider.name, RegisteredProvider.id))).all())
            for provider in load_providers(PROVIDERS_FILE):
                for model in provider.models:
                    session.add(
                        RegisteredModel(
                            provider_id=ids[provider.name],
                            name=model.name,
                            purpose=model.purpose,
                            dimensions=model.dimensions,
                            is_default=model.default,
                            score_limit=model.limit,
                        )
                    )
            await session.commit()
        await self.model_giver.refresh()

    async def rename_default_answering_model(self, name: str) -> None:
        """As a registry with another default answering model in place of the old one, which is no longer registered;
        the fake that answers and scans does not change."""
        await self._replace_default_model("answering", name=name)

    async def rename_default_embedding_model(self, name: str) -> None:
        """As a registry with another default embedding model in place of the old one, which is no longer registered;
        `restore` brings the old one back."""
        await self._replace_default_model("embedding", name=name)


def _provider_id(name: str):
    return select(RegisteredProvider.id).where(RegisteredProvider.name == name).scalar_subquery()


def make_search_index(
    session_factory,
    *,
    extractor=None,
    embedding=None,
    storage=None,
    scan_verdicts=None,
    providers=None,
    settings_for_tests=NONE,
) -> SearchIndex:
    """A real SearchIndex over the test database with fakes at its seams: the extractor, storage, and the fake
    registry `providers`, made with `embedding` and `scan_verdicts` as the on-premises provider's unless given. The
    scan flags nothing unless `scan_verdicts` is one the test holds. `settings_for_tests` are those it takes, none
    unless given."""
    providers = providers or FakeProviders(session_factory, embedding=embedding, scan_verdicts=scan_verdicts)
    return SearchIndex(
        session_factory=session_factory,
        extractor=extractor or FakeExtractor(),
        model_giver=providers.model_giver,
        storage=storage or FakeStorageService(),
        settings_for_tests=settings_for_tests,
    )


def with_installation_fakes(build, *, score: float = 1.0):
    """`build` for the models of a hub, with the installation's reranking and checking models as fakes that score
    every sentence alike (the reranking model by `score`), for a module that gives models built outside
    `FakeProviders`."""

    def built(provider, model, use):
        if use is InstallationUse.reranking:
            return FakeRerankingModel(otherwise=score)
        if use is InstallationUse.checking:
            return FakeCheckingModel()
        return build(provider, model, use)

    return built


async def model_giver_over(sessions, providers, *, build) -> ModelGiver:
    """The module that gives a model over a registry of `providers` alone, in place of the one the database of
    `sessions` was made with, building each model's client with `build`."""
    data_keys = get_settings().required_data_keys()
    async with sessions() as session:
        await session.execute(delete(RegisteredProvider))
        await registry.register(session, tuple(providers), data_keys)
        await session.commit()
    model_giver = ModelGiver(sessions, data_keys=data_keys, build=build)
    await model_giver.refresh()
    return model_giver


async def register_the_tests_providers(sessions) -> None:
    """Register the providers of tests/providers.toml in the database of `sessions`, as the api's first start imports
    them: for a database the migrations built outside the tests' template."""
    async with sessions() as session:
        await registry.import_file(session, PROVIDERS_FILE, get_settings().required_data_keys())
        await session.commit()
