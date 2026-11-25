"""Faithfulness, on invented answers and an invented judge: no model is asked."""

import pytest

from evaluation.harness.faithfulness import JUDGE, faithfulness_scores
from evaluation.harness.measures import UndecidedAnswers


def answer(id, repetition=1, end="answered", record="r", text="An answer."):
    return {
        "id": id,
        "repetition": repetition,
        "question": f"Question {id}?",
        "answer": text,
        "end": end,
        "record_id": f"{record}-{id}-{repetition}",
        "found": [{"passage_id": f"p-{id}"}],
    }


def test_faithfulness_is_judged_over_the_first_runs_answers_that_did_not_end_not_found():
    asked = []

    def judge(question, response, contexts):
        asked.append((question, response, contexts))
        return 0.75

    answers = [
        answer("Q01"),
        answer("Q02", end="unsupported"),
        answer("U01", end="not_found"),
        answer("Q01", repetition=2),
    ]
    scores = faithfulness_scores(answers, contexts_of=lambda a: [f"text of {a['found'][0]['passage_id']}"], judge=judge)
    assert scores == [
        {"id": "Q01", "record_id": "r-Q01-1", "end": "answered", "faithfulness": 0.75},
        {"id": "Q02", "record_id": "r-Q02-1", "end": "unsupported", "faithfulness": 0.75},
    ]
    assert asked[0] == ("Question Q01?", "An answer.", ["text of p-Q01"])


def test_faithfulness_stops_on_first_run_answers_without_a_record_end():
    with pytest.raises(UndecidedAnswers):
        faithfulness_scores([answer("Q01", end=None)], contexts_of=lambda a: [], judge=lambda *_: 1.0)


def test_the_judge_is_claude_opus_5_5():
    assert JUDGE == "claude-opus-5-5"
