"""NFR-04's criteria, decided from what `evaluation/verification/nfr04_faults.py` read before, during and after a fault."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "nfr04_faults", Path(__file__).resolve().parents[2] / "verification" / "nfr04_faults.py"
)
nfr04 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(nfr04)


def reading(current, passages, work, *, after_fault=True, at="t"):
    return {"at": at, "current": current, "passages": passages, "work": work, "attempts": {"new": 2},
            "after_fault": after_fault}


def test_nothing_is_lost_when_every_row_saved_before_is_there_unchanged_and_new_rows_do_not_count():
    before = {"pages": {"a": "1", "b": "2"}, "question_records": {"r": "9"}}
    after = {"pages": {"a": "1", "b": "2", "c": "3"}, "question_records": {"r": "9", "s": "8"}}
    assert nfr04.lost(before, after)["met"] is True

    gone = nfr04.lost(before, {"pages": {"a": "1"}, "question_records": {"r": "9"}})
    assert gone["met"] is False and gone["missing"] == {"pages": ["b"]}
    other = nfr04.lost(before, {"pages": {"a": "1", "b": "X"}, "question_records": {"r": "9"}})
    assert other["met"] is False and other["changed"] == {"pages": ["b"]}
    assert nfr04.lost(before, {"pages": {"a": "1", "b": "X"}, "question_records": {"r": "9"}},
                      leave_out={"pages": {"b"}})["met"] is True
    assert nfr04.lost(before, {"pages": before["pages"]})["missing"] == {"question_records": ["r"]}


def test_the_previous_version_stays_current_until_the_new_ones_work_is_done():
    samples = [
        reading("old", {"old": 2}, {"new": "indexing"}, after_fault=False),
        {"at": "x", "unreachable": True},
        reading("old", {"old": 2}, {"new": "queued"}),
        reading("new", {"new": 60}, {"new": "done"}),
    ]
    decided = nfr04.stayed_current(samples, "old", "new")
    assert decided["met"] is True and decided["unreachable"] == 1 and decided["of_them_after_the_fault"] == 1

    early = [samples[0], reading("new", {"new": 60}, {"new": "indexing"}, at="bad"), samples[3]]
    assert nfr04.stayed_current(early, "old", "new")["readings_where_the_previous_version_was_not_current"] == ["bad"]
    half = [samples[0], reading("old", {"old": 2, "new": 10}, {"new": "indexing"}, at="half"), samples[3]]
    assert nfr04.stayed_current(half, "old", "new")["met"] is False
    emptied = [samples[0], reading("old", {}, {"new": "queued"}, at="empty"), samples[3]]
    assert nfr04.stayed_current(emptied, "old", "new")["met"] is False
    never = samples[:3]
    assert nfr04.stayed_current(never, "old", "new")["completed"] is False
    assert nfr04.stayed_current(never, "old", "new")["met"] is False
    unseen = [samples[0], samples[3]]  # no reading between the fault and the end decides nothing
    assert nfr04.stayed_current(unseen, "old", "new")["met"] is False


def test_passages_are_not_duplicated_when_positions_are_unique_and_equal_a_clean_indexing():
    clean = [[0, "a"], [1, "b"], [2, "c"]]
    assert nfr04.passages_verdict([[0, "a"], [1, "b"], [2, "c"]], clean)["met"] is True
    twice = nfr04.passages_verdict([[0, "a"], [1, "b"], [1, "b"], [2, "c"]], clean)
    assert twice["met"] is False and twice["positions_unique"] is False
    assert nfr04.passages_verdict([[0, "a"], [1, "b"]], clean)["met"] is False
    assert nfr04.passages_verdict([[0, "a"], [1, "b"], [2, "X"]], clean)["same_text_at_each_position"] is False
    assert nfr04.passages_verdict([], [])["met"] is False


def test_an_error_is_shown_by_an_error_event_or_a_refusal_and_not_by_a_broken_connection():
    record = {"end": "failed", "reason": None}
    event = nfr04.question_verdict({"status": 200, "events": [{"type": "token"}, {"type": "error", "content": "No."}]}, record)
    assert event["error_shown"] == {"met": True, "carried": "error event", "message": "No."}
    assert event["recorded"] == {"met": True, "end": "failed", "reason": None}

    refused = nfr04.question_verdict({"status": 503, "body": "Unavailable", "events": []}, None)
    assert refused["error_shown"]["met"] is True and refused["recorded"]["met"] is False
    broken = nfr04.question_verdict({"status": 200, "events": [{"type": "token"}], "exception": "RemoteProtocolError"}, record)
    assert broken["error_shown"]["met"] is False and broken["error_shown"]["carried"] == "connection broken"
    silent = nfr04.question_verdict({"status": 200, "events": [{"type": "token"}]}, record)
    assert silent["error_shown"]["carried"] == "stream ended without an end"
    answered = nfr04.question_verdict({"status": 200, "events": [{"type": "done"}]}, {"end": "answered", "reason": None})
    assert answered["error_shown"]["met"] is False and answered["error_shown"]["carried"] == "answer completed"


def test_the_generated_text_is_the_same_for_a_seed_and_holds_no_request():
    assert nfr04.facts(3, 5) == nfr04.facts(3, 5) != nfr04.facts(4, 5)
    content, question = nfr04.storeroom("Velmora")
    assert "Velmora" in content and "Velmora" in question
    from course_work.services.content_scan import scan
    assert scan([nfr04.facts(3, 40), content]) == []
