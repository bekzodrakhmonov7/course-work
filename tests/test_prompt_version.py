"""Each question record a model answered keeps the version of the prompt's wording it was sent (`PROMPT_VERSION`), so
answers can be compared across wordings. The version is raised by hand: the wording is pinned here to its version, and
a changed wording whose version was not raised fails this test. Raise `PROMPT_VERSION`, then pin the new wording."""

import hashlib

from course_work.services.rag.ai_retrieval import PROMPT_VERSION, SYSTEM_PROMPT_TEMPLATE


def test_the_prompts_wording_is_the_one_its_version_names():
    wording = hashlib.sha256(SYSTEM_PROMPT_TEMPLATE.encode("utf-8")).hexdigest()

    assert (PROMPT_VERSION, wording) == (3, "a6d449aa5c51c0de1d96334edb06daf4a5cca506807a43eaaca66f2f20755f02")
