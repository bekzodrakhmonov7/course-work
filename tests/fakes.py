"""Test adapters for the seams behind the search index, attachment storage and email."""

from datetime import UTC, datetime, timedelta

from langchain_core.embeddings import DeterministicFakeEmbedding

from course_work.services.mail import Email, MailError
from course_work.services.search_index import ExtractionError, SearchIndex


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


class RecordingMailer:
    """Keeps every email in `sent` instead of sending it. Set `fail` to refuse them, as a dead mail server does."""

    def __init__(self):
        self.sent: list[Email] = []
        self.fail = False

    async def send(self, email: Email) -> None:
        if self.fail:
            raise MailError("The mail server is unavailable")
        self.sent.append(email)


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
    """Splits text on "|" instead of running Docling: "a|b" becomes two passages.

    Set `fail` to make every extraction raise, as Docling does on a broken file.
    """

    def __init__(self):
        self.fail = False
        # How many times the text of a page was extracted.
        self.pages_read = 0
        # How many times the text of an attachment's file was extracted.
        self.files_read = 0

    def html(self, html: str) -> list[str]:
        self.pages_read += 1
        return self._split(html)

    def file(self, content: bytes, content_type: str, filename: str = "") -> list[str]:
        self.files_read += 1
        # Reads text from any type it is handed: which types are searchable is the search index's to ask.
        # Docling never gives a NUL character, which a passage cannot hold; binary documents are full of them.
        return self._split(content.decode("utf-8", errors="replace").replace("\x00", ""))

    def _split(self, text: str) -> list[str]:
        if self.fail:
            raise ExtractionError("extraction failed")
        return [part.strip() for part in text.split("|") if part.strip()]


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


class NamedFakeEmbedding(DeterministicFakeEmbedding):
    """The fake embedding model under the name `model`, as a real one is named; a test may rename it."""

    model: str = "fake-embedding"


def fake_embedding(size: int = 16) -> DeterministicFakeEmbedding:
    """Equal text gets equal vectors, so a passage is the nearest match for its own text."""
    return NamedFakeEmbedding(size=size)


def make_search_index(session_factory, *, extractor=None, embedding="default", storage=None) -> SearchIndex:
    """A real SearchIndex over the test database with fakes at its three seams.

    Pass `embedding=None` for "no embedding model configured".
    """
    if embedding == "default":
        embedding = fake_embedding()
    storage = storage or FakeStorageService()
    return SearchIndex(
        session_factory=session_factory,
        extractor=extractor or FakeExtractor(),
        embeddings=lambda: embedding,
        storage=storage,
    )
