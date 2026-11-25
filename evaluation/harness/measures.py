"""The measures of a run folder of `ask` (ticket 06): source hit rate and what it rests on."""

from __future__ import annotations


def source_hit(answer: dict, expected: str, items: dict[str, dict]) -> bool:
    """Whether a passage given to the model (the question record's `found`) came from a version of the expected source,
    an item id of the fixture; `items` are those of the load's identifiers.json."""
    versions = set(items[expected]["versions"].values())
    return any(
        version in versions
        for passage in answer.get("found") or []
        for version in (passage.get("page_version_id"), passage.get("attachment_version_id"))
        if version
    )
