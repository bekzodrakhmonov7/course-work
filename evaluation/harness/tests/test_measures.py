"""The measures of a run, on invented answers: source hit rate, the "not found" share, which answers are timed."""

import pytest

from evaluation.harness.measures import (
    UndecidedAnswers,
    not_found_share,
    source_hit,
    source_hit_rate,
    timed_answers,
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
    "U01": {"language": "en", "covered": False},
    "U02": {"language": "lt", "covered": False},
}


def answer(id, repetition=1, end="answered", found=(), text="An answer."):
    return {"id": id, "repetition": repetition, "outcome": "answered", "end": end, "found": list(found), "answer": text}


def test_source_hit_rate_is_of_the_first_run_of_the_answerable_questions_with_the_lithuanian_apart():
    answers = [
        answer("Q01", found=[passage("pv3-2")]),
        answer("Q02", found=[passage("other")]),
        answer("Q02", repetition=2, found=[passage(attachment_version="av1-1")]),
        answer("U01", found=[passage("pv3-2")]),
    ]
    rate = source_hit_rate(answers, QUESTIONS, ITEMS)
    assert rate["all"] == {"hits": 1, "of": 2, "share": 0.5, "misses": ["Q02"]}
    assert rate["lt"] == {"hits": 0, "of": 1, "share": 0.0, "misses": ["Q02"]}


def test_not_found_share_is_of_the_first_run_of_the_questions_not_covered_listing_the_others_by_their_first_line():
    answers = [
        answer("U01", end="not_found"),
        answer("U02", end="answered", text="Kortelę gausite pirmą dieną.\nDaugiau."),
        answer("U02", repetition=2, end="not_found"),
        answer("Q01", end="not_found"),
    ]
    share = not_found_share(answers, QUESTIONS)
    assert share["all"] == {
        "not_found": 1,
        "of": 2,
        "share": 0.5,
        "others": [{"id": "U02", "end": "answered", "first_line": "Kortelę gausite pirmą dieną."}],
    }
    assert share["lt"]["not_found"] == 0 and share["lt"]["of"] == 1


def test_a_first_run_answer_without_a_record_end_stops_the_measures_until_the_author_decides_how_it_counts():
    refused = {"id": "Q01", "repetition": 1, "outcome": "refused", "end": None, "found": None}
    with pytest.raises(UndecidedAnswers, match="Q01"):
        source_hit_rate([refused], QUESTIONS, ITEMS)
    with pytest.raises(UndecidedAnswers, match="Q01"):
        not_found_share([refused], QUESTIONS)


def test_the_times_are_of_the_second_and_third_runs():
    answers = [answer("Q01", repetition=r) for r in (1, 2, 3)]
    assert [a["repetition"] for a in timed_answers(answers)] == [2, 3]
