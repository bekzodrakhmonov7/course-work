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


def test_event_attributes_count_what_each_type_lacks():
    from evaluation.harness.records import event_attributes

    whole = {"type": "sign_in_succeeded", "actor": {"id": "u1"}, "object_type": "user", "object_id": "u1",
             "source_address": "10.0.0.1", "occurred_at": "2026-12-16T10:00:00Z", "outcome": "success"}
    setting = {"type": "lockout_set", "actor": {"id": "u1"}, "object_type": None, "object_id": None, "hub": None,
               "source_address": None, "occurred_at": "2026-12-16T10:00:01Z", "outcome": "success"}
    stranger = whole | {"type": "sign_in_failed", "actor": None, "actor_email": "x@example", "object_id": None,
                        "hub": {"id": "h1"}}

    found = event_attributes([whole, whole, setting, stranger])

    assert found["sign_in_succeeded"] == {"events": 2, "without": {}, "never": []}
    assert found["lockout_set"] == {"events": 1, "without": {"object": 1, "network address": 1},
                                    "never": ["network address", "object"]}
    assert found["sign_in_failed"]["without"] == {}


def test_the_events_run_triggers_the_registry_limits_and_settings_and_names_the_operators_types():
    from evaluation.harness import events

    calls = []

    class Admin:
        def get(self, path, **kwargs):
            calls.append(("GET", path))
            if path == "/admin/providers":
                return [{"name": "ollama", "kind": "ollama", "address": "http://ollama:11434", "location": "on_premises",
                         "models": [{"name": "qwen3:8b", "purpose": "answering", "default": True, "limit": None,
                                     "takes_no_temperature": False, "no_thinking": True}]},
                        {"name": "tei", "kind": "tei", "address": "http://reranking", "location": "on_premises",
                         "models": [{"name": "r", "purpose": "reranking", "default": True, "limit": 0.1},
                                    {"name": "c", "purpose": "verification", "default": True, "limit": 0.5}]}]
            if path == "/admin/mail":
                return {"host": "mailpit", "port": 1025, "tls": "none", "sender": "w@x", "timeout_seconds": 10,
                        "password_set": False}
            return {"value": path}

        def _call(method):
            def call(self, path, **kwargs):
                calls.append((method, path, kwargs.get("json"), kwargs.get("params")))
            return call

        post, put, patch = _call("POST"), _call("PUT"), _call("PATCH")

        def request(self, method, path, **kwargs):
            calls.append((method, path, None, kwargs.get("params")))

    trigger = events.Trigger.__new__(events.Trigger)
    trigger.tag, trigger.sessions = "T", {"admin": Admin()}
    trigger.registry()
    trigger.model_limits()
    trigger.other_settings()

    made = [c for c in calls if c[0] != "GET"]
    assert made[0] == ("POST", "/admin/providers", {"name": "events-T", "kind": "ollama", "address": "http://ollama:11434",
                                                     "location": "on_premises"}, None)
    assert ("PUT", "/admin/default-models/answering", {"provider": "events-T", "name": "qwen3:8b"}, None) in made
    assert made.index(("PUT", "/admin/default-models/answering", {"provider": "ollama", "name": "qwen3:8b"}, None)) < \
        made.index(("DELETE", "/admin/providers/events-T/models", None, {"model": "qwen3:8b", "purpose": "answering"}))
    assert made[made.index(("DELETE", "/admin/providers/events-T", None, None)) - 1][0] == "DELETE"
    assert ("PUT", "/admin/limits/relevance", {"limit": 0.1}, None) in made
    assert ("PUT", "/admin/limits/checking", {"limit": 0.5}, None) in made
    for path in events.SETTINGS:
        assert ("PUT", path, {"value": path}, None) in made
    assert ("PUT", "/admin/mail", {"timeout_seconds": 10, "sender": "w@x", "host": "mailpit", "port": 1025,
                                   "tls": "none", "username": None, "password": None}, None) in made
    assert set(events.OPERATOR_ONLY) == {"data_key_added", "stored_data_re_encrypted"}


def test_the_runtime_is_paused_after_the_question_is_sent_and_brought_back(monkeypatch):
    from contextlib import contextmanager

    from evaluation.harness import events

    shell = []
    monkeypatch.setattr(events, "_shell", lambda command: shell.append(command))
    monkeypatch.setattr(events, "events_of", lambda streamed: streamed)
    monkeypatch.setattr(events.time, "sleep", lambda seconds: shell.append(f"sleep {seconds}"))

    class Viewer:
        def __init__(self):
            self.asked = 0

        def post(self, path, **kwargs):
            return {"id": "chat"}

        @contextmanager
        def ask(self, chat, question):
            self.asked += 1
            yield [{"type": "error"}] if self.asked == 2 else [{"type": "sentence"}, {"type": "done"}]

    trigger = events.Trigger.__new__(events.Trigger)
    trigger.sessions, trigger.hub_id, trigger.reasons = {"viewer": Viewer()}, "hub", {}
    trigger.pause_runtime, trigger.unpause_runtime = "pause", "unpause"

    found = trigger.provider_error()

    assert [t["events"] for t in found["tried"]] == [["sentence", "done"], ["error"]]
    assert shell == ["sleep 2.0", "pause", "unpause", "sleep 1.0", "pause", "unpause"]


def test_the_hub_model_is_named_by_the_installations_default_and_back():
    from evaluation.harness import events

    calls = []

    class HubAdmin:
        def get(self, path):
            return {"default_answering_model": {"provider": "ollama", "name": "qwen3:8b"}, "models": []}

        def patch(self, path, json):
            calls.append(json)

    trigger = events.Trigger.__new__(events.Trigger)
    trigger.sessions, trigger.hub_id = {"hub-admin": HubAdmin()}, "hub"
    trigger.hub_model_changed()

    assert calls == [{"answering_model": {"provider": "ollama", "name": "qwen3:8b"}},
                     {"answering_model": "installation_default"}]
