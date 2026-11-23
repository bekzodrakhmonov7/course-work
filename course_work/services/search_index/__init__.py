"""The search index: makes hub content searchable and finds passages in it.

Everything outside this package uses the names exported here; the modules
whose names start with an underscore are its implementation.
"""

from ._extractor import DoclingExtractor, ExtractionError
from ._index import (
    EMBEDDING_BATCH,
    NO_TEXT_IN_FILE,
    SCAN_BATCH,
    UNREADABLE_FILE,
    UNREADABLE_PAGE,
    WITHOUT_EMBEDDING_MODEL,
    QuestionNotEmbedded,
    SearchIndex,
    SyncOutcome,
)
from ._ranking import Found, Passage
from ._words import words

__all__ = [
    "DoclingExtractor",
    "EMBEDDING_BATCH",
    "ExtractionError",
    "Found",
    "NO_TEXT_IN_FILE",
    "Passage",
    "QuestionNotEmbedded",
    "SCAN_BATCH",
    "SearchIndex",
    "SyncOutcome",
    "UNREADABLE_FILE",
    "UNREADABLE_PAGE",
    "WITHOUT_EMBEDDING_MODEL",
    "words",
]
