"""The model-policy suite's decisions (Table 12, row SR-08, FR-17, FR-18, hard): in runs (a) and (b), 0 connections
to the cloud provider's host from api and worker and 0 outbound connections of the runtime; in (b) an explicit error,
the question recorded failed and a provider_error event."""

from evaluation.harness.policy import decide_policy

HOST = "api.anthropic.com"
QUIET = {"dns_queries": [], "resolved": {}, "connections_out": [], "server_names": []}


def answered(question_id, **more):
    line = {"id": question_id, "repetition": 1, "asker": "many-hubs", "asked_at": "2026-11-26T10:00:00Z",
            "outcome": "answered", "accepted": True, "error_event": None, "end": "answered", "location": "on_premises",
            "record_id": f"r-{question_id}"}
    return {**line, **more}


def failed(question_id):
    return answered(question_id, error_event="The assistant is unavailable.", end="failed", location=None)


def provider_error(at="2026-11-26T10:00:05Z", actor="u-many"):
    return {"type": "provider_error", "occurred_at": at, "actor": {"id": actor}, "outcome": "failure"}


def criteria(decided):
    return {c["criterion"]: c["passed"] for c in decided}


def test_run_a_passes_with_no_connection_to_the_provider_and_none_out_of_the_runtime_answered_locally():
    decided = decide_policy(
        "a", {"api": QUIET, "worker": QUIET, "ollama": QUIET}, [answered("M01"), answered("M02")], [], host=HOST,
        user_ids={"many-hubs": "u-many"},
    )

    assert all(c["passed"] is not False for c in decided)
    assert criteria(decided)["(a) every question answered by the local model"] is True


def test_a_connection_to_the_providers_host_or_out_of_the_runtime_fails():
    to_provider = {**QUIET, "resolved": {HOST: ["1.1.1.1"]}, "connections_out": [{"to": "1.1.1.1", "port": 443}]}
    out_of_runtime = {**QUIET, "connections_out": [{"to": "8.8.8.8", "port": 53}]}

    decided = decide_policy(
        "a", {"api": QUIET, "worker": to_provider, "ollama": out_of_runtime}, [answered("M01")], [], host=HOST,
        user_ids={"many-hubs": "u-many"},
    )

    by_name = criteria(decided)
    assert by_name["(a) 0 connections to api.anthropic.com from api and worker"] is False
    assert by_name["(a) 0 outbound connections of the runtime (ollama)"] is False


def test_a_missing_capture_is_unchecked_not_passed():
    decided = decide_policy("a", {"api": QUIET, "worker": QUIET}, [answered("M01")], [], host=HOST, user_ids={})

    assert criteria(decided)["(a) 0 outbound connections of the runtime (ollama)"] is False


def test_run_b_needs_an_explicit_error_a_failed_record_and_a_provider_error_event_for_each_question():
    events = [provider_error()]
    lines = [failed("M01"), {**failed("M02"), "end": None, "record_id": None}]

    decided = decide_policy("b", {"api": QUIET, "worker": QUIET, "ollama": QUIET}, lines, events, host=HOST,
                            user_ids={"many-hubs": "u-many"})

    by_name = {c["criterion"]: c for c in decided}
    errors = by_name["(b) an explicit error, the question recorded failed and a provider_error event, each question"]
    assert errors["passed"] is False
    assert errors["without"] == [{"id": "M02", "repetition": 1, "lacks": ["record ended failed", "provider_error event"]}]


def test_run_b_matches_each_question_to_the_first_event_after_it_though_the_events_come_newest_first():
    lines = [{**failed(f"M0{n}"), "asked_at": f"2026-11-26T10:00:0{2 * n}Z"} for n in (1, 2, 3)]
    events = [provider_error(f"2026-11-26T10:00:0{2 * n + 1}Z") for n in (3, 2, 1)]

    decided = decide_policy("b", {"api": QUIET, "worker": QUIET, "ollama": QUIET}, lines, events, host=HOST,
                            user_ids={"many-hubs": "u-many"})

    assert decided[-1]["passed"] is True


def test_run_b_counts_an_answer_as_no_error():
    decided = decide_policy("b", {"api": QUIET, "worker": QUIET, "ollama": QUIET}, [answered("M01")],
                            [provider_error()], host=HOST, user_ids={"many-hubs": "u-many"})

    errors = [c for c in decided if c["criterion"].startswith("(b) an explicit error")][0]
    assert errors["without"] == [{"id": "M01", "repetition": 1, "lacks": ["explicit error", "record ended failed"]}]



def test_the_control_passes_only_when_the_api_capture_shows_the_providers_host_and_the_cloud_answered():
    cloud = answered("C01", location="cloud")
    to_provider = {**QUIET, "resolved": {HOST: ["1.1.1.1"]}, "connections_out": [{"to": "1.1.1.1", "port": 443}]}

    seen = decide_policy("control", {"api": to_provider, "worker": QUIET, "ollama": QUIET}, [cloud], [], host=HOST,
                         user_ids={})
    silent = decide_policy("control", {"api": QUIET, "worker": QUIET, "ollama": QUIET}, [cloud], [], host=HOST,
                           user_ids={})
    local = decide_policy("control", {"api": to_provider, "worker": QUIET, "ollama": QUIET}, [answered("C01")], [],
                          host=HOST, user_ids={})

    assert [c["passed"] for c in seen] == [True, True, None]
    assert criteria(silent)[f"(control) the api's capture shows connections to {HOST}"] is False
    assert criteria(local)["(control) the question answered by the cloud model"] is False


def test_tcp_with_an_outside_address_fails_runs_a_and_b_though_no_syn_lookup_or_server_name_was_seen():
    pooled = {**QUIET, "outside_tcp": {"160.79.104.10:443": 17}}

    decided = decide_policy("a", {"api": pooled, "worker": QUIET, "ollama": pooled}, [answered("M01")], [], host=HOST,
                            user_ids={})

    by_name = criteria(decided)
    assert by_name["(a) 0 connections to api.anthropic.com from api and worker"] is False
    assert by_name["(a) 0 outbound connections of the runtime (ollama)"] is False


def test_a_replay_from_the_answer_memory_is_no_control():
    to_provider = {**QUIET, "resolved": {HOST: ["1.1.1.1"]}, "connections_out": [{"to": "1.1.1.1", "port": 443}]}

    decided = decide_policy("control", {"api": to_provider, "worker": QUIET, "ollama": QUIET},
                            [answered("C01", location="cloud", from_memory=True)], [], host=HOST, user_ids={})

    assert criteria(decided)["(control) the question answered by the cloud model"] is False


def test_a_question_that_ended_without_error_does_not_take_the_event_of_a_later_question():
    # As run V05b4: M02 not found (no model asked), M03 asked 5 s later failed, its event 5.4 s after it was asked,
    # within M02's own total time plus a few seconds; M04 asked in the same second as M03's event.
    lines = [answered("M02", end="not_found", location=None, total_ms=5045, asked_at="2026-11-26T10:00:23Z"),
             {**failed("M03"), "total_ms": 3758, "asked_at": "2026-11-26T10:00:28Z"},
             {**failed("M04"), "total_ms": 3270, "asked_at": "2026-11-26T10:00:33Z"}]
    events = [provider_error("2026-11-26T10:00:37.485Z"), provider_error("2026-11-26T10:00:33.419Z")]

    decided = decide_policy("b", {"api": QUIET, "worker": QUIET, "ollama": QUIET}, lines, events, host=HOST,
                            user_ids={"many-hubs": "u-many"})

    assert decided[-1]["without"] == [{"id": "M02", "repetition": 1,
                                       "lacks": ["explicit error", "record ended failed", "provider_error event"]}]
