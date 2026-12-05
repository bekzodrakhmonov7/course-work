"""The offline question check of the expected quotes' shape (spec, "Question file schema", "Question check"):
`expected_quotes` is parallel to `key_elements`, a list of sentences per element, on answerable questions only, and
`needs_attention` names an element and one of the builder's reasons."""

from evaluation.questions.check_questions import expected_quote_problems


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
