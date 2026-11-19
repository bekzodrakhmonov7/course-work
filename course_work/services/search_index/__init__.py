"""The search index: makes hub content searchable and finds passages in it.

Everything outside this package uses the names exported here; the modules
whose names start with an underscore are its implementation.
"""

from ._extractor import DoclingExtractor, ExtractionError
from ._index import UNREADABLE_FILE, UNREADABLE_PAGE, PageRebuild, SearchIndex, SyncOutcome
from ._ranking import Passage

__all__ = [
    "DoclingExtractor",
    "ExtractionError",
    "PageRebuild",
    "Passage",
    "SearchIndex",
    "SyncOutcome",
    "UNREADABLE_FILE",
    "UNREADABLE_PAGE",
]
