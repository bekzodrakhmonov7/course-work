"""The search index: makes hub content searchable and finds passages in it.

Everything outside this package uses the names exported here; the modules
whose names start with an underscore are its implementation.
"""

from ._extractor import DoclingExtractor, ExtractionError
from ._index import PageRebuild, SearchIndex, SyncOutcome
from ._ranking import Passage
from ._words import words

__all__ = [
    "DoclingExtractor",
    "ExtractionError",
    "PageRebuild",
    "Passage",
    "SearchIndex",
    "SyncOutcome",
    "words",
]
