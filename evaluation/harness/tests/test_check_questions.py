"""The question check (spec, "Stage 1: the question set": one question check serves both files; "Testing Decisions":
called on a written file, asserting the problems it lists). It is given a question file and that file's counts; the
frozen file checks as before. The offline check of the expected quotes' shape: `expected_quotes` is parallel to
`key_elements`, a list of sentences per element, on answerable questions only, and `needs_attention` names an element
and one of the builder's reasons."""

import re
from pathlib import Path

from evaluation.questions.check_questions import FROZEN_SET, check, expected_quote_problems, main

FROZEN_FILE = Path(__file__).resolve().parents[2] / "questions" / "questions.toml"
# What the question check printed of the frozen file before it was given a file and its counts.
FROZEN_FILE_AS_BEFORE = """\
answerable per hub: {'H1': 14, 'H2': 13, 'H3': 13, 'H6': 9}
answerable in Lithuanian per hub: {'H1': 2, 'H2': 4, 'H3': 2, 'H6': 9}
not covered per hub: {'H1': 3, 'H2': 4, 'H3': 3, 'H6': 4}
not covered in Lithuanian per hub: {'H2': 1, 'H3': 1, 'H6': 4}
not covered by kind: {'near_miss': 10, 'absent': 4}
attachment sources: 11
attachment formats: {'pdf': 4, 'docx': 2, 'xlsx': 3, 'md': 1, 'pptx': 1}
table sources: 10
superseded: 7
two key elements or more: 24
English questions on Lithuanian content: 2
Lithuanian questions on Lithuanian content: 14
development-set questions that look alike: none
problems: 0
"""


def test_the_frozen_file_given_with_its_counts_has_no_problem():
    assert check(FROZEN_FILE, FROZEN_SET).problems == []


def test_the_check_prints_of_the_frozen_file_what_it_printed_before_whether_the_file_is_named_or_not(capsys):
    assert main([]) == 0
    unnamed = capsys.readouterr().out
    assert main(["--questions", str(FROZEN_FILE), "--counts", "frozen"]) == 0
    named = capsys.readouterr().out

    assert unnamed == named
    # The development set may grow: how many of its questions were read is not part of what is compared.
    assert re.sub(r" \(of \d+\)$", "", named, flags=re.M) == FROZEN_FILE_AS_BEFORE


def answerable(**extra):
    return {"id": "Q01", "covered": True, "key_elements": ["six weeks", "the course"], **extra}


def test_a_question_without_expected_quotes_has_no_shape_problem():
    assert expected_quote_problems(answerable()) == []
    assert expected_quote_problems({"id": "U01", "covered": False}) == []


def test_one_list_of_sentences_per_key_element_and_marks_of_settled_reasons_pass():
    question = answerable(
        expected_quotes=[["Access after 6 weeks.", "Six weeks first."], []],
        needs_attention=[{"element": 1, "reason": "crosses_sentences"}],
    )

    assert expected_quote_problems(question) == []


def test_expected_quotes_not_parallel_to_the_key_elements_are_refused():
    assert expected_quote_problems(answerable(expected_quotes=[["Access after 6 weeks."]])) == [
        "Q01: 1 expected_quotes entries for 2 key elements"
    ]


def test_an_entry_that_is_not_a_list_of_sentences_is_refused():
    assert expected_quote_problems(answerable(expected_quotes=["Access after 6 weeks.", [""]])) == [
        "Q01: expected_quotes entry 1 is not a list of sentences",
        "Q01: expected_quotes entry 2 is not a list of sentences",
    ]


def test_an_element_with_no_expected_quote_must_be_marked():
    assert expected_quote_problems(answerable(expected_quotes=[["Access after 6 weeks."], []])) == [
        "Q01: key element 2 has no expected quote and no needs_attention"
    ]


def test_a_mark_must_name_an_element_of_the_question_and_a_known_reason():
    question = answerable(
        expected_quotes=[["Access after 6 weeks."], ["The course."]],
        needs_attention=[{"element": 2, "reason": "evidence_not_found"}, {"element": 0, "reason": "unclear"}],
    )

    assert expected_quote_problems(question) == [
        "Q01: needs_attention names element 2, which is no key element",
        "Q01: needs_attention reason 'unclear' is not one of crosses_sentences, evidence_not_found, in_several_items",
    ]


def test_a_question_not_covered_carries_no_expected_quotes():
    question = {"id": "U01", "covered": False, "expected_quotes": [], "needs_attention": []}

    assert expected_quote_problems(question) == [
        "U01: expected_quotes on a question not covered",
        "U01: needs_attention on a question not covered",
    ]
