"""The search index: makes hub content searchable and finds passages in it.

Everything outside this package uses the names exported here; the modules
whose names start with an underscore are its implementation.
"""

from ._extractor import DoclingExtractor, ExtractionError
from ._index import NO_TEXT_IN_FILE, UNREADABLE_FILE, UNREADABLE_PAGE, WITHOUT_EMBEDDING_MODEL, SearchIndex, SyncOutcome
from ._ranking import Found, Passage
from ._words import words

__all__ = [
    "DoclingExtractor",
    "ExtractionError",
    "Found",
    "NO_TEXT_IN_FILE",
    "Passage",
    "SearchIndex",
    "SyncOutcome",
    "UNREADABLE_FILE",
    "UNREADABLE_PAGE",
    "WITHOUT_EMBEDDING_MODEL",
    "words",
]
