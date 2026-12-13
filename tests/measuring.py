import uuid

from course_work.services.search_index import Passage


def passage(text: str) -> Passage:
    return Passage(
        id=uuid.uuid4(), page_id=uuid.uuid4(), hub_id=uuid.uuid4(), attachment_id=None,
        page_version_id=None, attachment_version_id=None, source_type="page", position=0,
        text=text, distance=0.2, meaning_place=1, word_place=None,
    )  # fmt: skip
