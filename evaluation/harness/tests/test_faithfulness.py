"""Faithfulness, on invented answers and an invented judge: no model is asked."""

import math

import pytest

from evaluation.harness.faithfulness import JUDGE, faithfulness, judge_environment


def answer(id, repetition=1, end="answered", passages=("p1",), **more):
    line = {
        "id": id,
        "repetition": repetition,
        "question": f"Question {id}?",
        "answer": f"Answer {id}.",
        "outcome": "answered",
        "accepted": True,
        "end": end,
        "record_id": f"r-{id}-{repetition}",
        "record_missing": False,
        "found": [{"passage_id": p} for p in passages],
    }
    return {**line, **more}


TEXTS = {"Q01#1": {"p1": "One."}, "Q02#1": {"p1": "One."}, "Q03#1": {"p1": "One."}, "Q04#1": {"p1": "One."}}


def test_the_mean_is_over_the_first_runs_answers_other_than_not_found_judged_against_their_passages_texts():
    asked = []

    def judge(question, response, contexts):
        asked.append((question, response, contexts))
        return {"Q01": 1.0, "Q02": 0.5}[question.split()[1].rstrip("?")]

    answers = [
        answer("Q01"),
        answer("Q02", end="unsupported"),
        answer("U01", end="not_found"),
        answer("Q01", repetition=2),
    ]
    rows, summary = faithfulness(answers, TEXTS, judge=judge, named={"judge": JUDGE, "ragas": "0.4.4"})
    assert asked[0] == ("Question Q01?", "Answer Q01.", ["One."])
    assert [(r["id"], r["faithfulness"]) for r in rows] == [("Q01", 1.0), ("Q02", 0.5)]
    assert summary["value"] == 0.75
    assert summary["n"] == 2
    assert summary["criterion"] == ">= 0.85" and summary["verdict"] == "not met"
    assert summary["judge"] == "claude-opus-5-5" and summary["ragas"] == "0.4.4"


def test_failed_stopped_and_answers_without_a_record_or_without_their_texts_are_not_judged_but_listed_and_counted():
    answers = [
        answer("Q01", end="failed"),
        answer("Q02", end="stopped"),
        answer("Q03", end=None, found=None, record_missing=True),
        answer("Q04", passages=("p1", "p9")),
        answer("Q05", end=None, found=None, outcome="refused", accepted=False),
    ]
    rows, summary = faithfulness(answers, TEXTS, judge=lambda *a: pytest.fail("not to be judged"), named={})
    assert summary["n"] == 0 and summary["value"] is None
    assert summary["not_judged"] == {
        "failed": ["Q01"],
        "stopped": ["Q02"],
        "record_missing": ["Q03"],
        "passages_not_read": ["Q04"],
        "refused": ["Q05"],
    }
    assert summary["counts"]["not_judged"] == 5
    assert next(r for r in rows if r["id"] == "Q04")["passages_not_read"] == "p9"


def test_a_nan_from_the_judge_is_left_out_of_the_mean_and_listed():
    rows, summary = faithfulness(
        [answer("Q01"), answer("Q02")],
        TEXTS,
        judge=lambda q, *_: math.nan if "Q02" in q else 0.9,
        named={},
    )
    assert summary["value"] == 0.9 and summary["n"] == 1
    assert summary["nan"] == ["Q02"] and summary["counts"]["nan"] == 1
    assert summary["verdict"] == "met"


def test_an_answer_built_from_quotes_is_judged_by_its_verified_sentences_alone_not_its_quotes_or_notes():
    asked = []

    def judge(question, response, contexts):
        asked.append(response)
        return 1.0

    quote = {"number": 1, "content": "One.", "title": "Page"}
    parts = [
        {"kind": "verified", "text": "First.", "quote_numbers": [1], "quotes": [quote]},
        {"kind": "removed", "quotes": [{**quote, "number": 2}]},
        {"kind": "verified", "text": "Second.", "quote_numbers": [1], "quotes": []},
    ]
    seen = "First.\n> [1] One. (Page)\nSummary sentence removed.\n> [2] One. (Page)\nSecond."

    faithfulness([answer("Q01", answer=seen, parts=parts)], TEXTS, judge=judge, named={})

    assert asked == ["First. Second."]


def test_an_answer_without_a_verified_sentence_is_not_judged_but_listed():
    parts = [{"kind": "removed", "quotes": [{"number": 1, "content": "One.", "title": "Page"}]}]

    rows, summary = faithfulness(
        [answer("Q01", parts=parts)], TEXTS, judge=lambda *a: pytest.fail("not to be judged"), named={}
    )

    assert summary["not_judged"] == {"no_verified_sentence": ["Q01"]}
    assert rows[0]["faithfulness"] is None


def test_the_judge_environment_is_its_exact_package_list_and_the_judge():
    written = judge_environment()
    assert written.startswith(f"judge = {JUDGE}\n")
    assert "\npytest==" in written


def test_the_judge_is_claude_opus_5_5():
    assert JUDGE == "claude-opus-5-5"
