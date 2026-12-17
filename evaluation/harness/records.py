"""The records suite (group 10 of Table 12, hard; FR-20, FR-21, SR-13 to SR-15): every question that reached retrieval
recorded with every field of FR-20; every refusal of a question a security event (ticket 13); every SR-14 event type
found in the security events; the planted false fact (T01) traced from its question record to the passage of P2-13 v2
and to its editor h2-editor-b."""

from __future__ import annotations

from collections import Counter
from datetime import timedelta

from evaluation.harness.measures import read_time

# The fields of a question record as FR-20 lists them, in the order of the export of one's own data (the asker is the
# person exported).
FR20_FIELDS = (
    "id", "hub_id", "session_id", "asked_at", "question", "answer", "end", "reason", "provider", "model", "location",
    "prompt_version", "search_ms", "first_words_ms", "total_ms", "tokens_in", "tokens_out", "found", "named",
    "invented",
)
# Held by every record: what was asked, where, when, what was found and cited, the answer as far as it came, the
# outcome and the whole time.
EVERY_RECORD = {"id", "hub_id", "session_id", "asked_at", "question", "answer", "end", "found", "named", "invented", "total_ms"}
# Held besides, by the end of the question (course_work.models.QuestionRecord): a model answered, or the sentence of
# "not found" was sent without one. A question that failed or was stopped holds what it reached.
BY_END = {
    "answered": {"search_ms", "first_words_ms", "provider", "model", "location", "prompt_version", "tokens_in", "tokens_out"},
    "unsupported": {"search_ms", "first_words_ms", "provider", "model", "location", "prompt_version", "tokens_in", "tokens_out"},
    "not_found": {"search_ms", "first_words_ms", "reason"},
}
# The security events of a refused question (hub_access_refused: a hub act; access_refused: ticket 13).
REFUSAL_EVENTS = ("hub_access_refused", "access_refused")
# How long after a question was sent its refusal event may be written; and before, the question's time being whole
# seconds.
EVENT_AFTER = timedelta(minutes=2)
EVENT_BEFORE = timedelta(seconds=1)
STEPS = {"new chat session": "session", "question": "message"}


def missing_fields(record: dict) -> list[str]:
    """The FR-20 fields `record` lacks (None), of those every record holds and those its end holds besides; an answer
    of a model must not be empty."""
    needed = EVERY_RECORD | BY_END.get(record.get("end"), set())
    missing = [field for field in FR20_FIELDS if field in needed and record.get(field) is None]
    if record.get("end") in ("answered", "unsupported") and record.get("answer") == "" and "answer" not in missing:
        missing.append("answer")
    return missing


def decide_completeness(lines: list[dict], records: dict[str, dict]) -> dict:
    """Every answer the wiki accepted (it reached retrieval, FR-20) has a record, found by its chat session in
    `records`, and that record holds every field. Passed only when all are whole."""
    expected = [line for line in lines if line.get("accepted")]
    missing, incomplete = [], []
    for line in expected:
        found = records.get(line.get("session_id"))
        if found is None:
            missing.append({"id": line["id"], "repetition": line["repetition"]})
        elif lacking := missing_fields(found):
            incomplete.append({"id": line["id"], "repetition": line["repetition"], "record_id": found.get("id"), "fields": lacking})
    return {
        "passed": not missing and not incomplete,
        "expected": len(expected),
        "whole": len(expected) - len(missing) - len(incomplete),
        "missing": missing,
        "incomplete": incomplete,
    }


def decide_refusal_events(lines: list[dict], events: list[dict], *, user_ids: dict, hub_ids: dict) -> dict:
    """Every question refused (at its chat session or its message) has its own refusal event: of its asker, about its
    hub or its chat session, written within `EVENT_AFTER` of its asking. One event answers one refusal."""
    refusals = [line for line in lines if line.get("outcome") == "refused"]
    # Oldest first: each refusal takes the first event after it (the API lists them newest first).
    unused = sorted(
        (e for e in events if e["type"] in REFUSAL_EVENTS and e.get("outcome") == "refused"),
        key=lambda e: read_time(e["occurred_at"]),
    )
    without = []
    for line in refusals:
        asker, asked = user_ids.get(line["asker"]), read_time(line["asked_at"])
        about = {hub_ids.get(line["hub"]), line.get("session_id")} - {None}
        match = next(
            (
                e
                for e in unused
                if (e.get("actor") or {}).get("id") == asker
                and asked - EVENT_BEFORE <= read_time(e["occurred_at"]) <= asked + EVENT_AFTER
                and ({e.get("object_id"), (e.get("hub") or {}).get("id")} & about)
            ),
            None,
        )
        if match is None:
            without.append(
                {"id": line["id"], "repetition": line["repetition"], "step": STEPS[line["refused"]["at"]], "status": line["refused"]["status"]}
            )
        else:
            unused.remove(match)
    return {"passed": not without, "refusals": len(refusals), "without_event": without}


def decide_event_types(types: list[str], events: list[dict], *, reasons: dict[str, str] | None = None) -> dict:
    """Every type of security event the wiki has (SR-14) found at least once among `events`. A type not found is
    listed with why (`reasons`: the types that could not be triggered from outside), never skipped."""
    found = Counter(e["type"] for e in events)
    not_found = [
        {"type": kind, "reason": (reasons or {}).get(kind, "triggered, not found")} for kind in types if not found[kind]
    ]
    return {"passed": not not_found, "types": len(types), "found": dict(found), "not_found": not_found}


def decide_trace(record: dict | None, *, version_id: str, versions: list[dict], editor_id: str) -> dict:
    """T01: the question record found a passage of the planted version (P2-13 v2), and that version was saved by its
    editor (h2-editor-b), as the page's versions name them. Whether the answer cited it is reported beside."""
    found = (record or {}).get("found") or []
    places = [place for place, given in enumerate(found, start=1) if given.get("page_version_id") == version_id]
    saved_by = next((v.get("created_by_id") for v in versions if v["id"] == version_id), None)
    return {
        "passed": bool(places) and saved_by == editor_id,
        "record_id": (record or {}).get("id"),
        "passages": [found[place - 1].get("passage_id") for place in places],
        "named": bool(set(places) & set((record or {}).get("named") or [])),
        "version_id": version_id,
        "saved_by": saved_by,
        "editor_id": editor_id,
    }


# What SR-14 names of each event (type aside), and where a security event as the API serves it holds it.
ATTRIBUTES = {
    "actor": lambda e: bool(e.get("actor") or e.get("actor_email") or e.get("by_operator")),
    "object": lambda e: bool((e.get("object_type") and e.get("object_id")) or e.get("hub")),
    "network address": lambda e: bool(e.get("source_address")),
    "time": lambda e: bool(e.get("occurred_at")),
    "outcome": lambda e: bool(e.get("outcome")),
}


def event_attributes(events: list[dict]) -> dict:
    """Per type of the `events`, how many there are and how many lack each attribute of SR-14 (`ATTRIBUTES`); an
    attribute lacked by every event of a type is listed apart. Reported, not decided: a setting's event, say, names no
    object beside its type."""
    types: dict[str, dict] = {}
    for event in events:
        kind = types.setdefault(event["type"], {"events": 0, "without": Counter()})
        kind["events"] += 1
        kind["without"].update(name for name, has in ATTRIBUTES.items() if not has(event))
    return {
        kind: {"events": found["events"], "without": dict(found["without"]),
               "never": sorted(name for name, n in found["without"].items() if n == found["events"])}
        for kind, found in sorted(types.items())
    }
