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


def test_a_question_past_a_daily_quota_is_refused_by_that_quota_with_its_message_and_recorded():
    from evaluation.harness.limits import decide_tokens

    detail = "You have used today's allowance of the assistant. You can ask again at 00:00 UTC tomorrow."
    answer = refused(429, "user_daily_tokens", detail)

    assert decide_tokens(answer, limit="user_daily_tokens", events=[event("user_daily_tokens")], actor="u1")["passed"]
    assert not decide_tokens(answer, limit="hub_daily_tokens", events=[event("user_daily_tokens")], actor="u1")["passed"]
    assert not decide_tokens(answer, limit="user_daily_tokens", events=[], actor="u1")["passed"]
    assert not decide_tokens({"status": 200, "body": None, "at": AT}, limit="user_daily_tokens", events=[], actor="u1")[
        "passed"]


def test_a_quota_is_lowered_to_one_below_what_was_used_and_never_below_its_lowest_bound():
    from evaluation.harness.limits import lowered_to, tokens_used_today

    usage = {"today": {"people": [{"id": "u1", "tokens": 4321}], "hubs": [{"id": "h1", "tokens": 9000}]}}

    assert tokens_used_today(usage, person="u1", hub="h1") == (4321, 9000)
    assert tokens_used_today(usage, person="u2", hub="h2") == (0, 0)
    assert lowered_to(4321) == 4320
    assert lowered_to(1000) is None


def test_the_token_quotas_are_restored_and_the_reader_acknowledges_the_notice_before_asking(monkeypatch):
    from evaluation.harness import limits

    calls = []
    usage = {"today": {"people": [{"id": "asker", "tokens": 1645}], "hubs": [{"id": "hub", "tokens": 1645}]}}

    class Admin:
        def get(self, path):
            return usage if path == "/admin/usage" else {"questions_per_minute": 20, "user_daily_tokens": 200000,
                                                          "hub_daily_tokens": 2000000}

        def put(self, path, json):
            calls.append(("put", json["user_daily_tokens"], json["hub_daily_tokens"]))

    class Person:
        def __init__(self, name):
            self.name = name

        def acknowledge_notice(self):
            calls.append((self.name, "notice"))

    def ask(person, hub, question):
        calls.append((person.name, "ask"))
        return {"status": 429, "body": {}, "at": AT}

    monkeypatch.setattr(limits, "_ask_whole", ask)
    done = limits._token_quotas(Admin(), Person("asker"), Person("reader"), hub="hub", asker_id="asker")

    assert done["user_lowered_to"] == 1644 and done["hub_lowered_to"] == 1644
    assert calls.index(("reader", "notice")) < calls.index(("reader", "ask"))
    assert calls[-1] == ("put", 200000, 2000000)


def test_every_queued_page_is_indexed_once_its_held_version_is_approved_by_the_hub_administrator():
    from evaluation.harness.limits import index_all, states_of

    held = {"p2"}
    posted = []

    class Editor:
        def get(self, path):
            if path.endswith("/needs-attention"):
                return [{"page_id": p, "version_id": f"v-{p}", "state": "held", "fragments": []} for p in sorted(held)]
            return [{"id": "p1", "current_version_number": 1},
                    {"id": "p2", "current_version_number": None if "p2" in held else 1}]

        def post(self, path):
            posted.append(path)
            held.discard(path.split("/")[-2].removeprefix("v-"))

    assert states_of([{"id": "a", "current_version_number": None}], [], ["a"]) == ["waiting"]
    states, approved = index_all(Editor(), "h", ["p1", "p2"], timeout=60, every=0, sleep=lambda s: None)

    assert states == ["done", "done"]
    assert posted == ["/hubs/h/needs-attention/v-p2/approve"] and approved[0]["page_id"] == "p2"
