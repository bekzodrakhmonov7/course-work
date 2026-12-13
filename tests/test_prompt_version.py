"""Each question record a model answered keeps the version of the prompt's wording it was sent (`PROMPT_VERSION`), so
answers can be compared across wordings. The version is raised by hand: the wording is pinned here to its version, and
a changed wording whose version was not raised fails this test. Raise `PROMPT_VERSION`, then pin the new wording."""

import hashlib

from course_work.services.rag.ai_retrieval import PROMPT_VERSION, SYSTEM_PROMPT_TEMPLATE


def test_the_prompts_wording_is_the_one_its_version_names():
    wording = hashlib.sha256(SYSTEM_PROMPT_TEMPLATE.encode("utf-8")).hexdigest()

    assert (PROMPT_VERSION, wording) == (4, "50daa6e62225c3d85246e5464d95627055f3547b2b19584bcd7d0cd89395c48a")
