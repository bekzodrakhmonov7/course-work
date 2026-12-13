"""How indexing is tuned, for the whole wiki: after how many minutes a delayed version is noticed, how many versions of a
hub may wait to be indexed, and the size and overlap of the passages text is split into. A wiki-wide setting.

Each is read when it is used: the notice when the indexing overview is read, the waiting versions when an act would
write indexing work, the passage size and overlap when a version is indexed. Passages already made stay as they are; a
change of the passage size rebuilds nothing.

The overlap is also read when a question is asked: while it is not 0, the first sentence of a passage that is not the
first of its page's text or attachment is given to the answering model as no neighbour of a chosen sentence
(`rag.given`). That rule follows the overlap in force at the question, not the overlap a passage was cut with: between
a change of the overlap from or to 0 and a rebuild of the search index, the cut tail a passage made before begins with
can be given as a neighbour, or a whole first sentence withheld.
"""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import IndexingSettings as IndexingSettingsRow
from course_work.models import User
from course_work.security_events import EventType
from course_work.services.wiki_wide_settings import WikiWideSetting

# The values in force until a system administrator sets others.
DELAY_NOTICE_MINUTES = 15
MOST_WAITING_VERSIONS = 100
PASSAGE_SIZE_TOKENS = 500
PASSAGE_OVERLAP_TOKENS = 50
# The bounds of what a system administrator sets, in whole minutes, versions and tokens. The overlap is also smaller
# than the size.
DELAY_NOTICE_MINUTES_AT_LEAST = 1
DELAY_NOTICE_MINUTES_AT_MOST = 1440
MOST_WAITING_VERSIONS_AT_LEAST = 1
MOST_WAITING_VERSIONS_AT_MOST = 10_000
PASSAGE_SIZE_TOKENS_AT_LEAST = 100
PASSAGE_SIZE_TOKENS_AT_MOST = 1000
PASSAGE_OVERLAP_TOKENS_AT_LEAST = 0
PASSAGE_OVERLAP_TOKENS_AT_MOST = 500

INDEXING_SETTINGS = WikiWideSetting(
    IndexingSettingsRow,
    {
        "delay_notice_minutes": DELAY_NOTICE_MINUTES,
        "most_waiting_versions": MOST_WAITING_VERSIONS,
        "passage_size_tokens": PASSAGE_SIZE_TOKENS,
        "passage_overlap_tokens": PASSAGE_OVERLAP_TOKENS,
    },
    EventType.indexing_settings_set,
)


@dataclass(frozen=True)
class PassageSize:
    """How text is split into passages: at most `tokens` tokens each, of the tokenizer
    passages are counted in, the next beginning with
    the last `overlap` of the one before."""

    tokens: int = PASSAGE_SIZE_TOKENS
    overlap: int = PASSAGE_OVERLAP_TOKENS


@dataclass(frozen=True)
class IndexingTuning:
    delay_notice_minutes: int
    most_waiting_versions: int
    passage_size_tokens: int
    passage_overlap_tokens: int

    @property
    def passage_size(self) -> PassageSize:
        return PassageSize(self.passage_size_tokens, self.passage_overlap_tokens)


async def indexing_tuning(session: AsyncSession) -> IndexingTuning:
    """The values in force: what a system administrator set, or the defaults until one does."""
    return IndexingTuning(**await INDEXING_SETTINGS.get(session))


async def set_indexing_tuning(session: AsyncSession, tuning: IndexingTuning, *, by: User) -> None:
    """Set the values from now on. Commits.

    The caller has checked that `by` is a system administrator, that each is within its bounds and that the overlap is
    smaller than the size.
    """
    await INDEXING_SETTINGS.set(session, dict(tuning.__dict__), by=by)
