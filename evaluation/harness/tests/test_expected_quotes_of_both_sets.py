"""The expected quotes of both question files as committed (spec "complex questions", "Stage 1: the question set"): the
frozen file and the complex file each hold, for every question rated by key elements, expected quotes parallel to
them, at least one for each, and no key element is left marked as needing attention, as the `quotes` command refuses
a file that holds such a mark. A question with no key element, one the documentation does not cover or a follow-up it
does not answer, has none. That each expected quote is a sentence of the current version of what its question names
is the check of a loaded installation (`expected-quotes --check`), no test."""

import tomllib
from pathlib import Path

import pytest

from evaluation.questions.check_questions import expected_quote_problems

QUESTION_FILES = Path(__file__).resolve().parents[2] / "questions"
FILES = ["questions.toml", "complex_questions.toml"]


def questions_of(name):
    return tomllib.loads((QUESTION_FILES / name).read_text(encoding="utf-8"))["questions"]


@pytest.mark.parametrize("name", FILES)
def test_every_question_rated_by_key_elements_has_an_expected_quote_for_each_of_them(name):
    rated = [q for q in questions_of(name) if q.get("key_elements")]

    assert rated
    for q in rated:
        assert len(q.get("expected_quotes", [])) == len(q["key_elements"]), q["id"]
        for quotes in q["expected_quotes"]:
            assert quotes and all(quote == " ".join(quote.split()) and quote for quote in quotes), q["id"]
            assert len(set(quotes)) == len(quotes), q["id"]


@pytest.mark.parametrize("name", FILES)
def test_a_question_with_no_key_element_has_no_expected_quotes_and_no_question_a_mark_left(name):
    questions = questions_of(name)

    assert [q["id"] for q in questions if not q.get("key_elements") and "expected_quotes" in q] == []
    assert [q["id"] for q in questions if "needs_attention" in q] == []
    assert [problem for q in questions for problem in expected_quote_problems(q)] == []


def test_the_frozen_file_rates_its_49_answerable_questions_and_the_complex_file_its_54():
    rated = {name: sum("expected_quotes" in q for q in questions_of(name)) for name in FILES}

    assert rated == {"questions.toml": 49, "complex_questions.toml": 54}
