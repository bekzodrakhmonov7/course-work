"""The measures of a run, on invented answers: source hit rate, the "not found" share and the times."""

import pytest

from evaluation.harness.measures import (
    nearest_rank,
    not_found_share,
    removed_sentences,
    source_hit,
    source_hit_rate,
    times,
)

# Of a load's identifiers.json: each item with the identifiers of its versions.
ITEMS = {
    "P1-03": {"hub": "H1", "kind": "page", "page_id": "p3", "versions": {"1": "pv3-1", "2": "pv3-2"}},
    "A3-01": {"hub": "H3", "kind": "attachment", "page_id": "p9", "attachment_id": "a1", "versions": {"1": "av1-1"}},
}


def passage(page_version=None, attachment_version=None):
    return {"passage_id": "x", "page_version_id": page_version, "attachment_version_id": attachment_version}


def test_an_answer_hits_when_a_passage_given_came_from_a_version_of_its_expected_page():
    assert source_hit({"found": [passage("other"), passage("pv3-2")]}, "P1-03", ITEMS)


def test_an_answer_hits_when_a_passage_given_came_from_its_expected_attachment():
    assert source_hit({"found": [passage(attachment_version="av1-1")]}, "A3-01", ITEMS)


def test_an_answer_misses_when_no_passage_came_from_its_expected_source():
    assert not source_hit({"found": [passage("other")]}, "P1-03", ITEMS)


def test_an_answer_without_passages_misses():
    assert not source_hit({"found": None}, "P1-03", ITEMS)
    assert not source_hit({}, "P1-03", ITEMS)


# Of questions.toml: each question's language, whether the documentation covers it, and its expected source.
QUESTIONS = {
    "Q01": {"language": "en", "covered": True, "source": "P1-03"},
    "Q02": {"language": "lt", "covered": True, "source": "A3-01"},
    "Q03": {"language": "en", "covered": True, "source": "P1-03"},
    "U01": {"language": "en", "covered": False},
    "U02": {"language": "lt", "covered": False},
}


def answer(id, repetition=1, end="answered", found=(), text="An answer.", **more):
    line = {
        "id": id,
        "repetition": repetition,
        "outcome": "answered",
        "accepted": True,
        "end": end,
        "found": None if found is None else list(found),
        "answer": text,
        "record_missing": False,
    }
    return {**line, **more}


def missing(id, repetition=1):
    """An answer the wiki accepted whose question record is not in the export."""
    return answer(id, repetition, end=None, found=None, record_missing=True, search_ms=None,
                  first_words_ms=None, total_ms=None)


def test_source_hit_rate_is_of_the_first_run_of_the_answerable_questions_with_the_lithuanian_apart():
    answers = [
        answer("Q01", found=[passage("pv3-2")]),
        answer("Q02", found=[passage("other")]),
        missing("Q03"),
        answer("Q02", repetition=2, found=[passage(attachment_version="av1-1")]),
        answer("U01", found=[passage("pv3-2")]),
    ]
    rows, summary = source_hit_rate(answers, QUESTIONS, ITEMS)
    assert [(r["id"], r["hit"], r["record"]) for r in rows] == [
        ("Q01", True, "kept"),
        ("Q02", False, "kept"),
        ("Q03", False, "record missing"),
    ]
    assert summary["all"]["value"] == pytest.approx(1 / 3)
    assert summary["all"]["n"] == 3
    assert summary["all"]["misses"] == ["Q02", "Q03"]
    assert summary["all"]["exclusions"] == {"record_missing_counted_as_miss": 1, "refused_counted_as_miss": 0}
    assert summary["all"]["criterion"] == ">= 0.90"
    assert summary["all"]["verdict"] == "not met"
    assert summary["lt"]["n"] == 1 and summary["lt"]["value"] == 0.0


def test_not_found_share_is_of_the_first_run_of_the_questions_not_covered_listing_the_others_by_their_first_line():
    answers = [
        answer("U01", end="not_found"),
        answer("U02", end="answered", text="Kortelę gausite pirmą dieną.\nDaugiau."),
        answer("U02", repetition=2, end="not_found"),
        answer("Q01", end="not_found"),
    ]
    rows, summary = not_found_share(answers, QUESTIONS)
    assert summary["all"]["value"] == 0.5 and summary["all"]["n"] == 2
    assert summary["all"]["others"] == [{"id": "U02", "end": "answered", "first_line": "Kortelę gausite pirmą dieną."}]
    assert summary["all"]["criterion"] == ">= 0.90" and summary["all"]["verdict"] == "not met"
    assert summary["lt"]["n"] == 1 and summary["lt"]["value"] == 0.0
    assert [(r["id"], r["not_found"]) for r in rows] == [("U01", True), ("U02", False)]


def test_a_question_not_covered_without_a_record_did_not_end_not_found_and_is_listed():
    rows, summary = not_found_share([missing("U01")], QUESTIONS)
    assert summary["all"]["value"] == 0.0
    assert summary["all"]["others"] == [{"id": "U01", "end": "record missing", "first_line": "An answer."}]


def test_nearest_rank_takes_the_value_at_the_rank_of_the_percentile_without_interpolation():
    values = [100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]
    assert nearest_rank(values, 50) == 500
    assert nearest_rank(values, 90) == 900
    assert nearest_rank(values, 95) == 1000
    assert nearest_rank([300, 100, 200], 50) == 200


def test_an_answer_without_a_time_lies_above_every_value():
    assert nearest_rank([100, None, 200, 300], 50) == 200
    assert nearest_rank([100, None, 200, 300], 90) is None


def timed(id, repetition, first, total, search=100, **more):
    return answer(id, repetition, search_ms=search, first_words_ms=first, total_ms=total, **more)


def test_the_time_criteria_are_shares_over_the_answerable_questions_of_runs_2_and_3():
    answers = [
        timed("Q01", 1, 99_000, 99_000),  # the first run is not timed
        timed("Q01", 2, 3_000, 10_000),
        timed("Q01", 3, 4_000, 20_000),
        timed("Q02", 2, 5_000, 12_000),
        timed("Q02", 3, 2_000, 21_000),
        timed("U01", 2, 9_000, 9_000),  # not covered: apart
    ]
    rows, summary = times(answers, QUESTIONS)
    answerable = summary["answerable"]["all"]
    assert answerable["n"] == 4
    assert answerable["first_words_within_4_s"]["value"] == 0.75
    assert answerable["first_words_within_4_s"]["criterion"] == ">= 0.90"
    assert answerable["first_words_within_4_s"]["verdict"] == "not met"
    assert answerable["total_within_20_s"]["value"] == 0.75
    assert answerable["percentiles"]["first_words_ms"] == {"p50": 3_000, "p90": 5_000, "p95": 5_000}
    assert summary["answerable"]["lt"]["n"] == 2
    not_covered = summary["not_covered"]["all"]
    assert not_covered["n"] == 1 and "verdict" not in not_covered["first_words_within_4_s"]
    assert [(r["id"], r["repetition"]) for r in rows] == [("Q01", 2), ("Q01", 3), ("Q02", 2), ("Q02", 3), ("U01", 2)]


def test_an_answer_without_a_time_misses_the_threshold_and_is_counted_never_left_out():
    answers = [
        timed("Q01", 2, 1_000, 2_000),
        missing("Q01", 3),
        timed("Q02", 2, 1_000, 2_000, end="failed"),
        {**answer("Q02", 3, end=None, found=None), "outcome": "refused", "accepted": False},
    ]
    rows, summary = times(answers, QUESTIONS)
    answerable = summary["answerable"]["all"]
    assert answerable["n"] == 4
    assert answerable["first_words_within_4_s"]["value"] == 0.25
    assert answerable["without_time"] == {"error": 0, "failed": 1, "stopped": 0, "record_missing": 1, "refused": 1}
    assert answerable["refused"] == [{"id": "Q02", "repetition": 3}]
    assert answerable["percentiles"]["total_ms"]["p50"] is None


def removal(reason, probability=None):
    return {"text": "A sentence [1].", "quote_numbers": [1], "reason": reason, "probability": probability}


def test_removed_sentences_are_counted_per_answer_by_reason_over_the_first_run_with_the_lithuanian_apart():
    answers = [
        answer("Q01", removed=[removal("number"), removal("checking", 0.2), removal("number")]),
        answer("Q02", removed=[removal("checking", 0.4)]),
        answer("U01", removed=[]),
        missing("Q03"),
        answer("Q01", repetition=2, removed=[removal("number")]),
    ]
    rows, summary = removed_sentences(answers, QUESTIONS)
    assert [(r["id"], r["number"], r["checking"], r["unchecked"], r["record"]) for r in rows] == [
        ("Q01", 2, 1, 0, "kept"),
        ("Q02", 0, 1, 0, "kept"),
        ("U01", 0, 0, 0, "kept"),
        ("Q03", 0, 0, 0, "record missing"),
    ]
    assert summary["all"]["n"] == 4
    assert summary["all"]["removed"] == {"number": 2, "checking": 2, "unchecked": 0}
    assert summary["all"]["answers_with_a_removed_sentence"] == 2
    assert summary["lt"]["removed"] == {"number": 0, "checking": 1, "unchecked": 0}
