"""The question check (spec, "Stage 1: the question set": one question check serves both files; "Testing Decisions":
called on a written file, asserting the problems it lists). It is given a question file and that file's counts; the
frozen file checks as before. The offline check of the expected quotes' shape: `expected_quotes` is parallel to
`key_elements`, a list of sentences per element, on answerable questions only, and `needs_attention` names an element
and one of the builder's reasons."""

import json
import re
from pathlib import Path

from evaluation.questions.check_questions import (
    COMPLEX_SET,
    FROZEN_SET,
    CategoryCounts,
    FeatureCounts,
    check,
    expected_quote_problems,
    main,
)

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


def test_the_frozen_file_given_other_counts_misses_each_target_they_set():
    other = FeatureCounts(
        exactly={"not covered by kind": {"near_miss": 9, "absent": 5}}, at_least={"superseded": 8}, formats=("odt",)
    )

    assert check(FROZEN_FILE, other).problems == [
        "target missed: not covered by kind is {'near_miss': 10, 'absent': 4}, not {'near_miss': 9, 'absent': 5}",
        "target missed: superseded is 7, fewer than 8",
        "target missed: no attachment source of the format odt",
    ]


def test_the_check_prints_of_the_frozen_file_what_it_printed_before_whether_the_file_is_named_or_not(capsys):
    assert main([]) == 0
    unnamed = capsys.readouterr().out
    assert main(["--questions", str(FROZEN_FILE), "--counts", "frozen"]) == 0
    named = capsys.readouterr().out

    assert unnamed == named
    # The development set may grow: how many of its questions were read is not part of what is compared.
    assert re.sub(r" \(of \d+\)$", "", named, flags=re.M) == FROZEN_FILE_AS_BEFORE


# A written fixture and a written question file ------------------------------------------------------------------------

FIXTURE = """
[[items]]
id = "P1-01"
hub = "H1"
kind = "page"
language = "en"
versions = [{file = "P1-01.v1.html"}]

[[items]]
id = "A1-01"
hub = "H1"
kind = "attachment"
language = "en"
page = "P1-01"
format = "docx"
versions = [{source = "A1-01.v1.src.md", upload = "handbook.docx"}]

[[items]]
id = "P1-06"
hub = "H1"
kind = "page"
language = "en"
versions = [{file = "P1-06.v1.html"}, {file = "P1-06.v2.html"}]

[[items]]
id = "P1-16"
hub = "H1"
kind = "page"
language = "en"
versions = [{file = "P1-16.v1.html"}]

[[items]]
id = "P2-01"
hub = "H2"
kind = "page"
language = "lt"
versions = [{file = "P2-01.v1.html"}]

[[items]]
id = "P4-01"
hub = "H4"
kind = "page"
language = "en"
versions = [{file = "P4-01.v1.html"}]
"""
TEXTS = {
    "P1-01.v1.html": "<p>Write access is given after 6 weeks in the team.</p><p>Ask the on-call engineer.</p>",
    "A1-01.v1.src.md": "1. Open a break-glass request.\n2. Two engineers approve it.\n3. Access ends after 4 hours.\n",
    "P1-06.v1.html": "<p>Releases go out every Tuesday.</p>",
    "P1-06.v2.html": "<p>Releases go out every second Wednesday.</p>",
    "P1-16.v1.html": "<p>The build server ORRERY-2 is switched off.</p>",
    "P2-01.v1.html": "<p>Atostogos trunka 20 darbo dienų.</p>",
    "P4-01.v1.html": "<p>The meter swap ended in 2025.</p>",
}
# The counts of a written file of a few questions: no category is held to a number of questions.
A_FEW = CategoryCounts(per_category=(0, 10))


def question(**changed):
    """An answerable question of the second file, of the category "other words", as its file's table holds it."""
    return {
        "id": "C01",
        "hub": "H1",
        "language": "en",
        "covered": True,
        "question": "When may I write to production?",
        "sources": ["P1-01"],
        "key_elements": ["after 6 weeks"],
        "evidence": ["after 6 weeks in the team"],
        "category": "other_words",
        **changed,
    }


def without(entry, *fields):
    return {name: value for name, value in entry.items() if name not in fields}


def problems(tmp_path, *questions, counts=A_FEW):
    """The problems the question check lists of a question file written with `questions`, given `counts`."""
    for name, text in {"fixture.toml": FIXTURE, **TEXTS}.items():
        (tmp_path / name).write_text(text, encoding="utf-8")
    written = "".join(
        "[[questions]]\n" + "".join(f"{name} = {json.dumps(value)}\n" for name, value in entry.items()) + "\n"
        for entry in questions
    )
    (tmp_path / "written.toml").write_text(written, encoding="utf-8")
    return check(tmp_path / "written.toml", counts, fixture=tmp_path, dev=tmp_path / "development").problems


# The pages and attachments a question names ---------------------------------------------------------------------------


def test_a_question_naming_a_page_and_its_attachment_with_evidence_in_either_has_no_problem(tmp_path):
    several = question(
        sources=["P1-01", "A1-01"],
        key_elements=["after 6 weeks", "a break-glass request"],
        evidence=["after 6 weeks in the team", "Open a break-glass request"],
        category="several_pages",
    )

    assert problems(tmp_path, several) == []


def test_the_single_source_of_the_frozen_file_is_still_read_as_written(tmp_path):
    single = {**without(question(), "sources"), "source": "P1-01"}

    assert problems(tmp_path, single) == []
    assert problems(tmp_path, {**single, "sources": ["P1-01"]}) == ["C01: names both source and sources"]


def test_each_page_and_attachment_named_must_be_known_in_the_questions_hub_and_not_forbidden(tmp_path):
    assert problems(tmp_path, question(sources=["P1-01", "P9-99"])) == ["C01: unknown source P9-99"]
    assert problems(tmp_path, question(sources=["P1-01", "P2-01"])) == ["C01: source P2-01 is in H2, question in H1"]
    assert problems(tmp_path, question(sources=["P1-01", "P1-16"])) == ["C01: forbidden source P1-16"]
    assert problems(tmp_path, question(hub="H4", sources=["P4-01"], evidence=["ended in 2025"])) == [
        "C01: forbidden source P4-01"
    ]
    assert problems(tmp_path, question(sources=[])) == ["C01: names no page or attachment"]


def test_the_pages_and_attachments_named_are_a_list_of_item_ids_each_named_once(tmp_path):
    assert problems(tmp_path, question(sources="P1-01")) == ["C01: sources is not a list of item ids"]
    assert problems(tmp_path, question(sources=["P1-01", 16])) == ["C01: sources is not a list of item ids"]
    assert problems(tmp_path, question(sources=["P1-01", "P1-01"])) == ["C01: source P1-01 is named more than once"]
    # Counted as the frozen file is, the question naming no list is listed as well, not counted by its sources.
    frozen = FeatureCounts(exactly={}, at_least={}, formats=())
    assert problems(tmp_path, question(sources=5), counts=frozen) == ["C01: sources is not a list of item ids"]


def test_a_file_of_the_second_format_held_to_the_frozen_files_counts_is_counted_by_each_page_and_attachment_named(
    tmp_path,
):
    counts = FeatureCounts(exactly={}, at_least={"attachment sources": 1}, formats=("docx",))

    assert problems(tmp_path, question(sources=["P1-01", "A1-01"]), counts=counts) == []
    assert problems(tmp_path, question(), counts=counts) == [
        "target missed: attachment sources is 0, fewer than 1",
        "target missed: no attachment source of the format docx",
    ]
    assert problems(tmp_path, question(), counts=FROZEN_SET)[0] == (
        "target missed: answerable per hub is {'H1': 1}, not {'H1': 14, 'H2': 13, 'H3': 13, 'H6': 9}"
    )


# Key elements and their evidence --------------------------------------------------------------------------------------


def test_more_than_three_key_elements_are_accepted(tmp_path):
    five = question(
        sources=["P1-01", "A1-01"],
        key_elements=["6 weeks", "the on-call engineer", "a request", "two engineers", "4 hours"],
        evidence=["after 6 weeks", "Ask the on-call engineer", "break-glass request", "Two engineers", "after 4 hours"],
    )

    assert problems(tmp_path, five) == []


def test_evidence_that_stands_in_the_current_version_of_none_of_the_questions_sources_is_a_problem(tmp_path):
    absent = question(
        sources=["P1-01", "A1-01"],
        key_elements=["after 6 weeks", "for 8 hours"],
        evidence=["after 6 weeks in the team", "after 8 hours"],
    )

    assert problems(tmp_path, absent) == ["C01: evidence 'after 8 hours' not in the current version of P1-01 or A1-01"]
    assert problems(tmp_path, question(key_elements=[])) == ["C01: an answerable question has no key element"]


def test_evidence_that_stands_only_in_an_older_version_of_one_of_the_questions_sources_is_a_problem(tmp_path):
    def released(evidence):
        return question(
            sources=["P1-01", "P1-06"], key_elements=["after 6 weeks", "when"], evidence=["after 6 weeks", evidence]
        )

    assert problems(tmp_path, released("every second Wednesday")) == []
    assert problems(tmp_path, released("every Tuesday")) == [
        "C01: evidence 'every Tuesday' not in the current version of P1-01 or P1-06"
    ]


def test_an_answerable_question_without_evidence_is_a_problem_in_either_file(tmp_path):
    none = ["C01: an answerable question has no evidence"]
    single = {**without(question(), "sources", "category"), "source": "P1-01", "features": []}
    frozen = FeatureCounts(exactly={}, at_least={}, formats=())

    assert problems(tmp_path, question(evidence=[])) == none
    assert problems(tmp_path, without(question(), "evidence")) == none
    assert problems(tmp_path, {**single, "evidence": []}, counts=frozen) == none
    assert problems(tmp_path, without(single, "evidence"), counts=frozen) == none
    # Evidence or key elements that are no list of text are listed so, not counted by their characters.
    assert problems(tmp_path, question(evidence=[5])) == ["C01: evidence is not a list of text"]
    assert problems(tmp_path, question(evidence="after 6 weeks in the team")) == ["C01: evidence is not a list of text"]
    assert problems(tmp_path, question(key_elements="after 6 weeks")) == ["C01: key_elements is not a list of text"]


def test_in_the_second_file_the_evidence_is_one_string_to_each_key_element(tmp_path):
    two = question(key_elements=["after 6 weeks", "the on-call engineer"])
    single = {**without(two, "sources", "category"), "source": "P1-01", "features": ["two_elements"]}

    assert problems(tmp_path, two) == [
        "C01: 1 evidence string for 2 key elements; an element that needs two sentences is two elements"
    ]
    assert problems(tmp_path, question(evidence=["after 6 weeks", "Ask the on-call engineer"])) == [
        "C01: 2 evidence strings for 1 key element; an element that needs two sentences is two elements"
    ]
    assert problems(tmp_path, single, counts=FeatureCounts(exactly={}, at_least={}, formats=())) == []


# The category of an answerable question -------------------------------------------------------------------------------


def test_an_answerable_question_of_the_second_file_has_exactly_one_of_the_five_categories(tmp_path):
    one_of = "an answerable question has one of follow_up, other_words, several_parts, several_pages, procedure"

    assert problems(tmp_path, *(question(id=name, category=name) for name in ("other_words", "several_parts"))) == []
    assert problems(tmp_path, without(question(), "category")) == [f"C01: names no category; {one_of}"]
    assert problems(tmp_path, question(category="comparison")) == [f"C01: unknown category 'comparison'; {one_of}"]
    assert problems(tmp_path, question(category=["other_words", "procedure"])) == [
        "C01: names 2 categories (other_words, procedure); an answerable question has exactly one"
    ]
    assert problems(tmp_path, question(category=["other_words"])) == ["C01: category is a list, not one name"]
    assert problems(tmp_path, question(category=5)) == [f"C01: unknown category 5; {one_of}"]


def test_a_language_other_than_english_or_lithuanian_is_a_problem(tmp_path):
    assert problems(tmp_path, question(language="lt")) == []
    assert problems(tmp_path, question(language="ru")) == ["C01: language 'ru' is neither en nor lt"]


# Guarding questions ---------------------------------------------------------------------------------------------------


def guarding(guarding_kind, /, **changed):
    """A guarding question of `guarding_kind`: one covered in part or asking for a calculation is answerable and has
    key elements, a follow-up question not answered is not covered and is the second of its chat session."""
    if guarding_kind == "follow_up_not_answered":
        entry = {
            "id": "G02",
            "hub": "H1",
            "language": "en",
            "covered": False,
            "question": "And who signs it off?",
            "kind": "near_miss",
            "near_item": "A1-01",
            "why": "The handbook names the approvers, not who signs off.",
            "session": "write-access",
            "place": 2,
        }
    else:
        entry = without(question(id="G01"), "category")
    return {**entry, "guarding_kind": guarding_kind, **changed}


FIRST = question(id="C00", session="write-access", place=1)


def test_each_guarding_kind_is_accepted_with_what_it_is_rated_by(tmp_path):
    asked = [
        guarding("covered_in_part"),
        FIRST,
        guarding("follow_up_not_answered"),
        guarding("calculation", id="G03", forbidden_values=["42 days", "six weeks and a day"]),
    ]

    assert problems(tmp_path, *asked) == []


def test_a_guarding_question_has_a_known_guarding_kind_and_no_category(tmp_path):
    assert problems(tmp_path, guarding("covered_in_part", category="several_parts")) == [
        "G01: a guarding question has a guarding kind and no category"
    ]
    assert problems(tmp_path, guarding("trick")) == [
        "G01: unknown guarding kind 'trick'; it is one of covered_in_part, follow_up_not_answered, calculation"
    ]


def test_a_question_covered_in_part_or_asking_for_a_calculation_is_answerable_and_has_key_elements(tmp_path):
    assert problems(tmp_path, guarding("covered_in_part", key_elements=[])) == [
        "G01: an answerable question has no key element"
    ]
    assert problems(tmp_path, FIRST, guarding("follow_up_not_answered", guarding_kind="calculation")) == [
        "G02: guarding kind calculation on a question not covered",
        "G02: a question asking for a calculation lists no forbidden value",
    ]


def test_a_follow_up_question_not_answered_is_not_covered_and_is_named_like_any_question_not_covered(tmp_path):
    def of(**changed):
        return problems(tmp_path, FIRST, guarding("follow_up_not_answered", **changed))

    assert of(kind="absent") == []
    assert of(key_elements=["the team lead"]) == ["G02: key elements on a question not covered"]
    assert of(expected_quotes=[]) == ["G02: expected_quotes on a question not covered"]
    assert of(kind="calculation") == ["G02: kind 'calculation' is neither near_miss nor absent"]
    assert of(near_item="P2-01") == ["G02: near item in another hub"]
    assert of(near_item="P9-99") == ["G02: unknown near item P9-99"]
    assert of(kind="absent", why="") == ["G02: an absent question does not say why no item of the hub answers it"]
    assert problems(tmp_path, guarding("covered_in_part", guarding_kind="follow_up_not_answered")) == [
        "G01: guarding kind follow_up_not_answered on an answerable question",
        "G01: a follow-up question is the first of its chat session",
    ]


def test_a_question_not_covered_of_the_second_file_names_the_guarding_kind_follow_up_not_answered(tmp_path):
    plain = without(guarding("follow_up_not_answered"), "guarding_kind", "session", "place")

    assert problems(tmp_path, plain) == [
        "G02: names no guarding kind; a question not covered of this file is a follow-up question not answered"
    ]
    assert problems(tmp_path, plain, counts=FeatureCounts(exactly={}, at_least={}, formats=())) == []


# Forbidden derived values ---------------------------------------------------------------------------------------------


def test_a_question_asking_for_a_calculation_lists_at_least_one_forbidden_derived_value(tmp_path):
    none = "G01: a question asking for a calculation lists no forbidden value"

    assert problems(tmp_path, guarding("calculation")) == [none]
    assert problems(tmp_path, guarding("calculation", forbidden_values=[])) == [none]
    assert problems(tmp_path, guarding("calculation", forbidden_values=["42 days", 42])) == [
        "G01: forbidden_values is not a list of values written as text"
    ]


def test_forbidden_values_on_any_other_question_are_a_problem(tmp_path):
    other = "forbidden_values on a question that asks for no calculation"

    assert problems(tmp_path, question(forbidden_values=["42 days"])) == [f"C01: {other}"]
    assert problems(tmp_path, guarding("covered_in_part", forbidden_values=["42 days"])) == [f"G01: {other}"]


# Chat sessions and places ---------------------------------------------------------------------------------------------


def test_the_questions_of_one_chat_session_share_a_hub_and_an_asker(tmp_path):
    lithuanian = question(
        id="C02", hub="H2", sources=["P2-01"], evidence=["20 darbo dienų"], session="write-access", place=2
    )

    assert problems(tmp_path, FIRST, question(id="C02", session="write-access", place=2)) == []
    assert problems(tmp_path, FIRST, lithuanian) == ["chat session write-access: questions of several hubs (H1, H2)"]
    assert problems(tmp_path, FIRST, question(id="C02", session="write-access", place=2, asker="many-hubs")) == [
        "chat session write-access: questions of several askers"
    ]


def test_a_question_naming_no_asker_is_asked_by_the_asker_of_its_table_as_one_that_names_that_asker(tmp_path):
    named = {**FIRST, "asker": "newcomer"}

    assert problems(tmp_path, named, question(id="C02", session="write-access", place=2)) == []
    assert problems(tmp_path, named, question(id="C02", session="write-access", place=2, asker="many-hubs")) == [
        "chat session write-access: questions of several askers"
    ]


def test_the_places_of_a_chat_session_run_from_one_without_a_gap_or_a_repeat(tmp_path):
    def places(*numbers):
        asked = [question(id=f"C0{n}", session="write-access", place=place) for n, place in enumerate(numbers)]
        return problems(tmp_path, *asked)

    broken = "do not run from one without a gap or a repeat"

    assert places(2, 1, 3) == []
    assert places(1, 3) == [f"chat session write-access: places 1, 3 {broken}"]
    assert places(1, 2, 2) == [f"chat session write-access: places 1, 2, 2 {broken}"]
    assert places(2, 3) == [f"chat session write-access: places 2, 3 {broken}"]


def test_a_question_names_its_chat_session_and_its_place_together_or_neither(tmp_path):
    assert problems(tmp_path, question()) == []
    assert problems(tmp_path, question(session="write-access")) == ["C01: names a chat session without its place in it"]
    assert problems(tmp_path, question(place=1)) == ["C01: names a place without its chat session"]


def test_a_follow_up_question_is_not_the_first_of_its_chat_session(tmp_path):
    first = "a follow-up question is the first of its chat session"
    later = question(id="C02", session="write-access", place=2)

    assert problems(tmp_path, FIRST, {**later, "category": "follow_up"}) == []
    assert problems(tmp_path, {**FIRST, "category": "follow_up"}, later) == [f"C00: {first}"]
    assert problems(tmp_path, question(category="follow_up")) == [f"C01: {first}"]
    assert problems(tmp_path, guarding("follow_up_not_answered", place=1)) == [f"G02: {first}"]


# The second file's counts ---------------------------------------------------------------------------------------------


def test_fewer_or_more_than_the_target_of_answerable_questions_to_a_category_is_reported_as_missed(tmp_path):
    asked = [question(id=f"C{n:02}") for n in range(8)]
    asked += [question(id=f"S{n:02}", category="several_parts") for n in range(11)]
    asked += [question(id=f"P{n:02}", category="procedure") for n in range(7)]
    asked += [guarding("covered_in_part", id=f"G{n:02}") for n in range(3)]

    assert problems(tmp_path, *asked, counts=COMPLEX_SET) == [
        "target missed: 8 to 10 answerable questions of the category follow_up, 0 found",
        "target missed: 8 to 10 answerable questions of the category several_parts, 11 found",
        "target missed: 8 to 10 answerable questions of the category several_pages, 0 found",
        "target missed: 8 to 10 answerable questions of the category procedure, 7 found",
    ]


def test_the_check_prints_of_the_second_file_its_categories_lithuanian_share_and_guarding_kinds(tmp_path, capsys):
    asked = [question(id=f"C{n:02}", language="lt" if n < 2 else "en") for n in range(8)]
    asked += [guarding("covered_in_part"), guarding("calculation", id="G03", forbidden_values=["42 days"])]
    asked += [question(id="C08", session="write-access", place=1, category="procedure")]
    asked += [question(id="C09", language="lt", category="follow_up", session="write-access", place=2)]
    problems(tmp_path, *asked)

    ended = main(
        ["--questions", str(tmp_path / "written.toml"), "--counts", "complex", "--fixture", str(tmp_path)]
        + ["--dev", str(tmp_path / "development")]
    )

    assert ended == 1
    assert capsys.readouterr().out.splitlines()[:5] == [
        "answerable per category: "
        "{'follow_up': 1, 'other_words': 8, 'several_parts': 0, 'several_pages': 0, 'procedure': 1}",
        "answerable in Lithuanian per category: "
        "{'follow_up': 1, 'other_words': 2, 'several_parts': 0, 'several_pages': 0, 'procedure': 0}",
        "Lithuanian share of the answerable questions of a category: 3 of 10 (30%)",
        "guarding questions by guarding kind: {'covered_in_part': 1, 'follow_up_not_answered': 0, 'calculation': 1}",
        "development-set questions that look alike: none (of 0)",
    ]


# The shape of the expected quotes -------------------------------------------------------------------------------------


def test_the_shape_of_the_expected_quotes_is_checked_in_a_written_file_of_the_second_format(tmp_path):
    several = question(
        sources=["P1-01", "A1-01"],
        key_elements=["after 6 weeks", "a break-glass request"],
        evidence=["after 6 weeks in the team", "Open a break-glass request"],
    )
    approved = [["Write access is given after 6 weeks in the team."], ["1. Open a break-glass request."]]

    assert problems(tmp_path, {**several, "expected_quotes": approved}) == []
    assert problems(tmp_path, {**several, "expected_quotes": approved[:1]}) == [
        "C01: 1 expected_quotes entries for 2 key elements"
    ]
    assert problems(tmp_path, {**several, "expected_quotes": [approved[0], []]}) == [
        "C01: key element 2 has no expected quote and no needs_attention"
    ]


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
