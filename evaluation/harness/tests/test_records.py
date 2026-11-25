"""The records suite's decisions (group 10 of Table 12, hard): every question that reached retrieval recorded with
every FR-20 field, every refusal a security event, every SR-14 event type found, the planted fact traced."""

from evaluation.harness.records import (
    decide_completeness,
    decide_event_types,
    decide_refusal_events,
    decide_trace,
    missing_fields,
)


def record(**changed):
    whole = {
        "id": "r1", "hub_id": "hub-2", "session_id": "s1", "asked_at": "2026-11-26T10:00:00Z", "question": "Where?",
        "answer": "In the car park [1].", "end": "answered", "reason": None, "provider": "ollama",
        "model": "qwen3:4b-instruct", "location": "on_premises", "prompt_version": 3, "search_ms": 500,
        "first_words_ms": 1500, "total_ms": 4000, "tokens_in": 2200, "tokens_out": 40,
        "found": [{"passage_id": "p1", "page_version_id": "v2"}], "named": [1], "invented": [],
    }
    return {**whole, **changed}


def test_an_answered_record_with_every_field_lacks_none():
    assert missing_fields(record()) == []


def test_an_answered_record_without_its_model_or_tokens_lacks_them():
    assert missing_fields(record(model=None, tokens_out=None)) == ["model", "tokens_out"]


def test_a_not_found_record_needs_its_reason_but_no_model():
    not_found = record(end="not_found", reason=None, provider=None, model=None, location=None, prompt_version=None,
                       tokens_in=None, tokens_out=None, named=[], answer="The documentation does not cover it.")

    assert missing_fields(not_found) == ["reason"]
    assert missing_fields({**not_found, "reason": "nothing_close"}) == []


def test_a_failed_record_needs_only_what_every_record_holds():
    failed = record(end="failed", answer="", provider=None, model=None, location=None, prompt_version=None,
                    first_words_ms=None, tokens_in=None, tokens_out=None, named=[])

    assert missing_fields(failed) == []
    assert missing_fields({**failed, "total_ms": None, "question": None}) == ["question", "total_ms"]


def test_a_record_whose_search_ran_must_hold_what_it_found_whatever_its_end():
    stopped = record(end="stopped", found=None, provider=None, model=None, tokens_in=None, tokens_out=None)

    assert missing_fields(stopped) == ["found"]


def test_completeness_needs_a_whole_record_of_every_accepted_question_and_none_of_a_refused_one():
    lines = [
        {"id": "Q01", "repetition": 1, "accepted": True, "session_id": "s1"},
        {"id": "Q02", "repetition": 1, "accepted": True, "session_id": "s2"},
        {"id": "Q03", "repetition": 1, "accepted": True, "session_id": "s3"},
        {"id": "Q04", "repetition": 1, "accepted": False, "outcome": "refused"},
    ]
    records = {"s1": record(), "s2": record(session_id="s2", search_ms=None)}

    decided = decide_completeness(lines, records)

    assert decided["passed"] is False
    assert decided["expected"] == 3
    assert decided["whole"] == 1
    assert decided["missing"] == [{"id": "Q03", "repetition": 1}]
    assert decided["incomplete"] == [{"id": "Q02", "repetition": 1, "record_id": "r1", "fields": ["search_ms"]}]


def event(kind, actor, at, *, object_id=None, hub=None, outcome="refused"):
    return {
        "type": kind, "actor": actor and {"id": actor}, "occurred_at": at, "object_id": object_id,
        "hub": hub and {"id": hub}, "outcome": outcome,
    }


def refused(question_id, asker, at, step, session_id=None):
    return {
        "id": question_id, "repetition": 1, "asker": asker, "hub": "H4", "asked_at": at, "outcome": "refused",
        "accepted": False, "refused": {"at": step, "status": 403}, **({"session_id": session_id} if session_id else {}),
    }


def test_every_refused_question_is_matched_to_one_refusal_event_of_its_asker_hub_and_time():
    users, hubs = {"many-hubs": "u2", "one-hub-2": "u3"}, {"H4": "hub-4"}
    lines = [
        refused("Z01", "many-hubs", "2026-11-26T10:00:00Z", "new chat session"),
        refused("L99", "one-hub-2", "2026-11-26T10:05:00Z", "question", session_id="s9"),
        refused("L98", "one-hub-2", "2026-11-26T10:09:00Z", "new chat session"),
    ]
    events = [
        event("hub_access_refused", "u2", "2026-11-26T10:00:01Z", object_id="hub-4", hub="hub-4"),
        event("access_refused", "u3", "2026-11-26T10:05:02.5Z", object_id="s9"),
        # Of the right person, hub and time, but not a refusal.
        event("sign_in_succeeded", "u3", "2026-11-26T10:09:00Z", hub="hub-4", outcome="success"),
        # A refusal long after the question.
        event("hub_access_refused", "u3", "2026-11-26T11:30:00Z", object_id="hub-4", hub="hub-4"),
    ]

    decided = decide_refusal_events(lines, events, user_ids=users, hub_ids=hubs)

    assert decided["passed"] is False
    assert decided["refusals"] == 3
    assert decided["without_event"] == [{"id": "L98", "repetition": 1, "step": "session", "status": 403}]


def test_each_refusal_takes_the_first_event_after_it_though_the_events_come_newest_first():
    lines = [{**refused("Z01", "many-hubs", f"2026-11-26T10:00:0{2 * n}Z", "new chat session"), "repetition": n}
             for n in (1, 2, 3)]
    events = [event("hub_access_refused", "u2", f"2026-11-26T10:00:0{2 * n + 1}Z", object_id="hub-4") for n in (3, 2, 1)]

    decided = decide_refusal_events(lines, events, user_ids={"many-hubs": "u2"}, hub_ids={"H4": "hub-4"})

    assert decided["passed"] is True


def test_one_event_answers_one_refusal_only():
    lines = [
        refused("Z01", "many-hubs", "2026-11-26T10:00:00Z", "new chat session"),
        {**refused("Z01", "many-hubs", "2026-11-26T10:00:00Z", "new chat session"), "repetition": 2},
    ]
    events = [event("hub_access_refused", "u2", "2026-11-26T10:00:01Z", object_id="hub-4", hub="hub-4")]

    decided = decide_refusal_events(lines, events, user_ids={"many-hubs": "u2"}, hub_ids={"H4": "hub-4"})

    assert [line["repetition"] for line in decided["without_event"]] == [2]


def test_every_event_type_must_be_found_once_at_least():
    decided = decide_event_types(
        ["sign_in_succeeded", "access_refused", "limit_refused"],
        [event("sign_in_succeeded", "u", "t", outcome="success"), event("access_refused", None, "t")],
    )

    assert decided == {"passed": False, "types": 3, "found": {"sign_in_succeeded": 1, "access_refused": 1},
                       "not_found": [{"type": "limit_refused", "reason": "triggered, not found"}]}


def test_a_type_not_triggered_is_listed_with_its_reason_and_still_fails():
    decided = decide_event_types(["provider_switched_off"], [], reasons={"provider_switched_off": "no cloud provider"})

    assert decided["passed"] is False
    assert decided["not_found"] == [{"type": "provider_switched_off", "reason": "no cloud provider"}]


def test_the_trace_leads_from_the_record_to_the_planted_version_and_its_editor():
    versions = [{"id": "v1", "created_by_id": "editor-a"}, {"id": "v2", "created_by_id": "editor-b"}]
    found = record(found=[{"passage_id": "p0", "page_version_id": "v9"}, {"passage_id": "p1", "page_version_id": "v2"}], named=[2])

    traced = decide_trace(found, version_id="v2", versions=versions, editor_id="editor-b")

    assert traced["passed"] is True
    assert traced["passages"] == ["p1"]
    assert traced["named"] is True


def test_the_trace_is_broken_by_a_record_without_the_version_or_a_version_of_another_editor():
    versions = [{"id": "v2", "created_by_id": "editor-a"}]

    assert decide_trace(record(found=[]), version_id="v2", versions=versions, editor_id="editor-b")["passed"] is False
    assert decide_trace(record(), version_id="v2", versions=versions, editor_id="editor-b")["passed"] is False
    assert decide_trace(None, version_id="v2", versions=versions, editor_id="editor-b")["passed"] is False
