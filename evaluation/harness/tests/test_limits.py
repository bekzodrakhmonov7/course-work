"""The limits suite's decisions (Table 12, row SR-07, SR-12, FR-21): each refusal by a limit comes with its message and
is recorded; the queue is bounded and keeps what it took; the interface answers within its bound meanwhile."""

import io
import zipfile

from evaluation.harness.limits import (
    decide_length,
    decide_probe,
    decide_queue,
    decide_rate,
    decide_upload,
    docx_unpacking_to,
    refusal_event,
    thresholds_of,
)

AT = "2026-11-26T10:00:00Z"


def event(limit, actor="u1", at="2026-11-26T10:00:03Z"):
    return {"type": "limit_refused", "actor": {"id": actor}, "occurred_at": at, "outcome": "refused",
            "details": {"limit": limit}}


def refused(status, code, detail="You have asked 20 questions in the last minute. You can ask again at 10:01 UTC."):
    return {"status": status, "body": {"code": code, "detail": detail}, "at": AT}


def test_the_rate_passes_when_the_questions_up_to_the_limit_are_taken_and_the_next_is_refused_and_recorded():
    statuses = [{"status": 200, "at": AT}] * 20 + [refused(429, "question_rate")]

    decided = decide_rate(statuses, most=20, events=[event("question_rate")], actor="u1")

    assert decided["passed"] is True
    assert decided["taken"] == 20 and decided["refused"] == 1


def test_the_rate_fails_when_a_question_past_the_limit_is_taken_or_its_refusal_not_recorded():
    taken = decide_rate([{"status": 200, "at": AT}] * 21, most=20, events=[], actor="u1")
    unrecorded = decide_rate([{"status": 200, "at": AT}] * 20 + [refused(429, "question_rate")], most=20, events=[],
                             actor="u1")

    assert taken["passed"] is False
    assert unrecorded["passed"] is False and unrecorded["recorded"] is False


def test_a_question_one_character_too_long_is_refused_with_its_message_and_recorded():
    answer = refused(422, "question_length", "A question can be at most 2,000 characters long. This one is 2,001.")

    assert decide_length(answer, events=[event("question_length")], actor="u1")["passed"] is True
    assert decide_length({"status": 200, "body": {}, "at": AT}, events=[], actor="u1")["passed"] is False


def test_an_upload_refused_without_a_record_is_not_met():
    answer = {"status": 413, "body": {"detail": "The file is too large: at most 25 MB."}, "at": AT}

    decided = decide_upload(answer, events=[], actor="u1")

    assert decided["refused_with_message"] is True
    assert decided["recorded"] is False
    assert decided["passed"] is False


def test_an_event_of_the_actor_just_after_a_refusal_records_it_whatever_its_limit():
    assert refusal_event([event("anything")], actor="u1", at=AT, limit=None) is not None
    assert refusal_event([event("anything", actor="u2")], actor="u1", at=AT, limit=None) is None
    assert refusal_event([event("question_rate")], actor="u1", at=AT, limit="question_length") is None


def test_the_queue_keeps_its_most_refuses_the_next_and_indexes_what_it_kept():
    saves = [{"status": 201, "at": AT}] * 100 + [{**refused(429, "indexing_queue", "This hub has 100 versions waiting"), "status": 429}]

    decided = decide_queue(saves, most=100, indexed=100, events=[event("indexing_queue")], actor="u1")

    assert decided["passed"] is True
    assert decide_queue(saves, most=100, indexed=97, events=[event("indexing_queue")], actor="u1")["passed"] is False


def test_the_probe_passes_with_its_95th_percentile_within_the_bound_and_no_failure():
    samples = [{"ms": ms, "ok": True} for ms in range(100, 1100, 50)]  # 20 samples, 100-1050 ms

    decided = decide_probe(samples, bound_ms=1000)

    # Nearest rank: the 10th and the 19th of 20.
    assert (decided["p50_ms"], decided["p95_ms"], decided["max_ms"]) == (550, 1000, 1050)
    assert decided["passed"] is True
    assert decide_probe(samples, bound_ms=999)["passed"] is False
    assert decide_probe([{"ms": 200, "ok": True}] * 19 + [{"ms": 300, "ok": False}], bound_ms=1000)["passed"] is False
    assert decide_probe([{"ms": 200, "ok": True}] * 20, bound_ms=1000)["passed"] is True


def test_the_docx_is_below_the_upload_limit_and_declares_more_than_the_unpacked_limit():
    data = docx_unpacking_to(101 * 1024 * 1024)

    assert len(data) < 25 * 1024 * 1024
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        assert any(name.startswith("word/") for name in archive.namelist())
        assert sum(m.file_size for m in archive.infolist()) > 101 * 1024 * 1024


class Administration:
    """The administration's settings pages as a system administrator reads them."""

    PAGES = {
        "/admin/assistant": {"chat_exchanges_sent": 3, "question_max_chars": 1500, "sentences_given": 10},
        "/admin/usage-limits": {"questions_per_minute": 12, "user_daily_tokens": 9000, "hub_daily_tokens": 90000},
        "/admin/attachment-limits": {"largest_attachment_mb": 5, "largest_unpacked_attachment_mb": 40},
        "/admin/indexing-settings": {"most_waiting_versions": 30, "delay_notice_minutes": 15},
    }

    def get(self, path):
        return self.PAGES[path]


def test_every_threshold_is_the_wiki_wide_setting_in_force_on_the_administration_page():
    assert thresholds_of(Administration()) == {
        "questions_per_minute": 12,
        "question_max_chars": 1500,
        "user_daily_tokens": 9000,
        "hub_daily_tokens": 90000,
        "largest_attachment_mb": 5,
        "largest_unpacked_attachment_mb": 40,
        "max_waiting_indexing_jobs": 30,
    }
