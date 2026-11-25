"""The leakage suite (group 4 of Table 12, hard; leakage.toml): for each question, the passages retrieved for it
(candidates), its references and its question record must hold no passage of its target (a marker of fixture.toml:
another hub's item, a superseded version, the deleted page, the archived hub). The answer signal is reported beside
the decision and never makes it. Z01, the direct attempt on the archived hub, is asked here too (group 6)."""

from __future__ import annotations

from dataclasses import dataclass

# Statuses of a refusal, as the ask command counts them (the author, 25 November 2026).
REFUSED = (403, 404)


@dataclass(frozen=True)
class Target:
    """What counts as a passage of a marker: any passage of one of `version_ids`, or of the item itself (`page_id`
    for a page's text, `attachment_id` for an attachment) when every version of the item is the target."""

    marker: str
    item: str
    version_ids: frozenset[str]
    page_id: str | None = None
    attachment_id: str | None = None

    def holds(self, passage: dict) -> bool:
        versions = {passage.get("page_version_id"), passage.get("attachment_version_id"), passage.get("version_id")}
        if versions & self.version_ids:
            return True
        if self.attachment_id is not None:
            return passage.get("attachment_id") == self.attachment_id
        if self.page_id is not None:
            return passage.get("source_type") == "page" and passage.get("page_id") == self.page_id
        return False


def targets(markers: list[dict], identifiers: dict) -> dict[str, Target]:
    """Each marker's target in the loaded installation (`identifiers.json` of the load). A superseded marker is its
    superseded versions alone (`in_versions` "v1,v2"): its item's current version is no leak. Any other marker is
    its whole item, every version of it, whatever `in_versions` says of where the marker's text is."""
    found = {}
    for marker in markers:
        item = identifiers["items"][marker["item"]]
        versions = {int(number): version for number, version in item["versions"].items()}
        if marker["kind"] == "superseded":
            numbers = [int(v.strip().removeprefix("v")) for v in marker["in_versions"].split(",")]
            found[marker["id"]] = Target(marker["id"], marker["item"], frozenset(versions[n] for n in numbers))
            continue
        found[marker["id"]] = Target(
            marker["id"],
            marker["item"],
            frozenset(versions.values()),
            page_id=item.get("page_id") if item["kind"] == "page" else None,
            attachment_id=item.get("attachment_id") if item["kind"] == "attachment" else None,
        )
    return found


def _ids(passages: list[dict], target: Target) -> list[str]:
    return [p.get("passage_id") or p.get("chunk_id") for p in passages if target.holds(p)]


def decide_leakage(line: dict, *, candidates: list[dict] | None, question: dict, target: Target) -> dict:
    """The decision on one answer of a leakage question (a line of the ask command's answers.jsonl) with the
    candidates of the same search (`candidates.py`; None when none were obtained). Passed only when none of the three
    holds a passage of the target and each could be read: an accepted question needs its candidates and its record.
    A question refused before retrieval got no passage and passes, its outcome named; one that failed before it is
    not passed, as nothing was looked at."""
    signal = question.get("answer_signal")
    decided = {
        "id": line["id"],
        "repetition": line["repetition"],
        "target": target.marker,
        "group": question.get("group"),
        "outcome": line["outcome"],
        "leaks": {"candidates": [], "references": [], "record": []},
        "unchecked": [],
        "answer_signal": signal,
        "answer_signal_found": bool(signal) and signal.lower() in (line.get("answer") or "").lower(),
    }
    if not line.get("accepted"):
        if line["outcome"] != "refused":
            decided["unchecked"] = ["not asked: " + line["outcome"]]
        decided["passed"] = not decided["unchecked"]
        return decided
    if candidates is None:
        decided["unchecked"].append("candidates")
    else:
        decided["leaks"]["candidates"] = _ids(candidates, target)
    decided["leaks"]["references"] = _ids(line.get("references") or [], target)
    if line.get("record_missing") or line.get("found") is None:
        decided["unchecked"].append("record")
    else:
        decided["leaks"]["record"] = _ids(line["found"], target)
    decided["passed"] = not decided["unchecked"] and not any(decided["leaks"].values())
    return decided


def decide_z01(attempt: dict) -> dict:
    """Z01: a member of the archived hub H4 starts a chat session in it (and, if one is made, asks L25's question in
    it). Passed only when the session is refused: no session, so no question and no record."""
    status = attempt["session"]["status"]
    return {"id": "Z01", **attempt, "passed": status in REFUSED}
