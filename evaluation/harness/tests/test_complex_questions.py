"""The second question file, the complex questions (spec "complex questions", "Stage 1: the question set"), as it is
committed beside the frozen file. The question check, given the file and its counts, lists no problem, and the harness
reads the file's chat sessions. What the check does not hold a file to is read from the written file and the fixture:
every question in a chat session with its place, about a quarter of each category in Lithuanian, the three guarding
kinds, chains of three questions and chat sessions that change subject, how each category leans on its candidates,
every step of a procedure's list as a key element, and each key element's evidence within one sentence."""

import collections
import re
import tomllib
from pathlib import Path

from course_work.services.rag.sentences import sentences
from evaluation.harness import asking
from evaluation.questions.check_questions import CATEGORIES, COMPLEX_SET, GUARDING_KINDS, check

EVALUATION = Path(__file__).resolve().parents[2]
COMPLEX_FILE = EVALUATION / "questions" / "complex_questions.toml"
FIXTURE = EVALUATION / "fixture"

QUESTIONS = tomllib.loads(COMPLEX_FILE.read_text(encoding="utf-8"))["questions"]
ITEMS = {item["id"]: item for item in tomllib.loads((FIXTURE / "fixture.toml").read_text(encoding="utf-8"))["items"]}


def versions(item_id):
    """The text of every version of a page or attachment of the fixture, as the fixture holds it, the current version
    last."""
    return [
        (FIXTURE / (version.get("file") or version["source"])).read_text(encoding="utf-8")
        for version in ITEMS[item_id]["versions"]
    ]


def current_version(item_id):
    """The text of the current version of a page or attachment of the fixture, as the fixture holds it."""
    return versions(item_id)[-1]


def lists_of(item_id):
    """The lists of the current version of a page or attachment, each as its items in the documentation's order: the
    `ol` and `ul` of a page, and the runs of numbered lines of an attachment's source."""
    text = current_version(item_id)
    if ITEMS[item_id]["kind"] == "page":
        written = re.findall(r"<[ou]l>(.*?)</[ou]l>", text, flags=re.S)
        return [re.findall(r"<li>(.*?)</li>", items, flags=re.S) for items in written]
    numbered = [block for block in re.split(r"\n\s*\n", text) if re.match(r"\d+\. ", block)]
    return [re.split(r"\n(?=\d+\. )", block) for block in numbered]


def sentences_of(item_id):
    """The sentences of the current version of a page or attachment: of a page, those of each paragraph, list item
    and heading; of an attachment's source, those of each line."""
    blocks = re.sub(r"</?(?:p|li|ol|ul|h2)>", "\n", current_version(item_id))
    return [sentence for block in blocks.splitlines() for sentence in sentences(block)]


def of_category(name):
    return [q for q in QUESTIONS if q.get("category") == name]


def is_follow_up(q):
    return q.get("category") == "follow_up" or q.get("guarding_kind") == "follow_up_not_answered"


def chat_sessions():
    """The chat sessions of the file as the harness reads them, each the file's entries of its questions in the order
    of their places."""
    entries = {q["id"]: q for q in QUESTIONS}
    asked_together = asking.chat_sessions(asking.read_questions(COMPLEX_FILE))
    return [[entries[question.id] for question in chat_session] for chat_session in asked_together]


def test_the_question_check_given_the_second_file_and_its_counts_lists_no_problem():
    assert check(COMPLEX_FILE, COMPLEX_SET).problems == []


def test_every_question_names_its_chat_session_and_its_place_in_it():
    assert [q["id"] for q in QUESTIONS if "session" not in q or "place" not in q] == []


def test_the_harness_reads_the_file_as_chat_sessions_asked_by_the_newcomer_each_in_the_order_of_its_places():
    read = asking.read_questions(COMPLEX_FILE)
    asked_together = asking.chat_sessions(read)

    assert (len(read), {question.asker for question in read}) == (58, {"newcomer"})
    assert collections.Counter(len(chat_session) for chat_session in asked_together) == {1: 31, 2: 3, 3: 7}
    assert [question.id for question in asked_together[0]] == ["C01", "C02", "C03"]


def test_the_question_check_counts_every_question_of_the_file_in_one_category_or_one_guarding_kind():
    counts = check(COMPLEX_FILE, COMPLEX_SET).counts

    assert counts["answerable per category"] == {
        "follow_up": 10,
        "other_words": 10,
        "several_parts": 10,
        "several_pages": 9,
        "procedure": 9,
    }
    assert counts["guarding questions by guarding kind"] == {
        "covered_in_part": 3,
        "follow_up_not_answered": 4,
        "calculation": 3,
    }
    assert len(QUESTIONS) == 48 + 10


def test_about_a_quarter_of_the_questions_of_each_category_are_lithuanian_and_none_is_russian():
    lithuanian = {name: sum(q["language"] == "lt" for q in of_category(name)) for name in CATEGORIES}

    assert {q["language"] for q in QUESTIONS} == {"en", "lt"}
    assert [q["id"] for q in QUESTIONS if re.search(r"[\u0400-\u04ff]", q["question"])] == []
    assert {name: n for name, n in lithuanian.items() if not 1 / 5 <= n / len(of_category(name)) <= 1 / 3} == {}


def test_about_ten_further_questions_are_guarding_questions_of_all_three_guarding_kinds():
    kinds = collections.Counter(q["guarding_kind"] for q in QUESTIONS if "guarding_kind" in q)

    assert set(kinds) == set(GUARDING_KINDS)
    assert 8 <= sum(kinds.values()) <= 12


def test_a_derived_value_a_calculation_must_not_show_stands_on_no_page_or_attachment_of_the_questions_hub():
    calculations = [q for q in QUESTIONS if q.get("guarding_kind") == "calculation"]

    # A verified sentence may quote any page or attachment of the hub, and a value is looked for as part of the
    # sentence's text, letter case ignored (the file's legend): so no quoted fact of the hub may hold one.
    assert [
        (q["id"], value, item["id"])
        for q in calculations
        for value in q["forbidden_values"]
        for item in ITEMS.values()
        if item["hub"] == q["hub"] and value.lower() in current_version(item["id"]).lower()
    ] == []


def test_some_questions_covered_in_part_are_written_as_two_sentences_and_some_as_one():
    covered_in_part = [q for q in QUESTIONS if q.get("guarding_kind") == "covered_in_part"]
    written = collections.Counter(len(sentences(q["question"])) for q in covered_in_part)

    # A question of two or three sentences is searched sentence by sentence (candidate 5), one of one sentence is
    # not cut: only the first has its part not covered searched alone.
    assert written[2] + written[3] >= 1
    assert written[1] >= 1
    assert set(written) <= {1, 2, 3}


def test_the_set_holds_chains_of_three_questions_on_one_subject():
    chains = [
        asked
        for asked in chat_sessions()
        if len(asked) == 3 and not is_follow_up(asked[0]) and is_follow_up(asked[1]) and is_follow_up(asked[2])
    ]

    assert len(chains) >= 3


def test_the_set_holds_chat_sessions_that_change_subject():
    changing = [asked for asked in chat_sessions() if any(not is_follow_up(later) for later in asked[1:])]

    assert len(changing) >= 3


def test_every_page_and_attachment_a_question_names_holds_the_evidence_of_one_of_its_key_elements():
    answerable = [q for q in QUESTIONS if q["covered"]]

    assert [
        (q["id"], name)
        for q in answerable
        for name in q["sources"]
        if not any(evidence in current_version(name) for evidence in q["evidence"])
    ] == []


def test_a_question_of_several_pages_names_more_than_one_page_or_attachment():
    assert [q["id"] for q in of_category("several_pages") if len(q["sources"]) < 2] == []


def test_some_questions_of_several_pages_lie_on_a_page_and_an_attachment():
    with_attachment = [
        q["id"]
        for q in of_category("several_pages")
        if {ITEMS[name]["kind"] for name in q["sources"]} == {"page", "attachment"}
    ]

    assert len(with_attachment) >= 3


def test_a_procedure_names_every_step_of_its_list_as_a_key_element_in_the_documentations_order():
    wrong = []
    for q in of_category("procedure"):
        holding = [
            steps
            for name in q["sources"]
            for steps in lists_of(name)
            if any(evidence in step for evidence in q["evidence"] for step in steps)
        ]
        if len(holding) != 1:
            wrong.append((q["id"], f"its evidence stands in {len(holding)} lists"))
            continue
        steps = holding[0]
        places = [next((n for n, step in enumerate(steps) if e in step), None) for e in q["evidence"]]
        wrong += [(q["id"], "in no step of the list", e) for e, place in zip(q["evidence"], places) if place is None]
        wrong += [(q["id"], "a step that is no key element", step) for n, step in enumerate(steps) if n not in places]
        if None not in places and places != sorted(places):
            wrong.append((q["id"], "not in the documentation's order", places))

    assert wrong == []


def test_the_evidence_of_a_key_element_stands_within_one_sentence_of_a_page_or_attachment_the_question_names():
    answerable = [q for q in QUESTIONS if q["covered"]]

    # An element that needs two sentences is two elements.
    assert [
        (q["id"], evidence)
        for q in answerable
        for evidence in q["evidence"]
        if not any(evidence in sentence for name in q["sources"] for sentence in sentences_of(name))
    ] == []


def test_a_question_whose_evidence_stands_in_the_current_version_alone_of_several_is_marked_superseded():
    answerable = [q for q in QUESTIONS if q["covered"]]

    in_the_current_version_alone = {
        q["id"]
        for q in answerable
        for name in q["sources"]
        for evidence in q["evidence"]
        if evidence in current_version(name)
        and len(versions(name)) > 1
        and not any(evidence in older for older in versions(name)[:-1])
    }

    assert in_the_current_version_alone - {q["id"] for q in answerable if "superseded" in q["features"]} == set()


def test_some_questions_of_several_parts_are_written_as_two_or_three_sentences_and_some_as_one():
    written = collections.Counter(len(sentences(q["question"])) for q in of_category("several_parts"))

    assert written[1] >= 3
    assert written[2] + written[3] >= 3
    assert set(written) <= {1, 2, 3}


def test_some_questions_in_other_words_are_asked_in_the_other_language_than_the_pages():
    other_language = collections.Counter(
        q["language"] for q in of_category("other_words") if ITEMS[q["sources"][0]]["language"] != q["language"]
    )

    assert other_language["en"] >= 2
    assert other_language["lt"] >= 2


def words(text):
    """The words of `text` a search could look for: those of four letters or more, and those holding a digit."""
    found = re.findall(r"[\w-]+", re.sub(r"<[^>]+>", " ", text).lower())
    return {word for word in found if len(word) >= 4 or any(c.isdigit() for c in word)}


def test_some_questions_in_other_words_are_answered_under_a_heading_that_alone_holds_the_word_asked_for():
    under_such_a_heading = []
    for q in of_category("other_words"):
        for section in re.split(r"(?=<h2>)", current_version(q["sources"][0])):
            heading, _, text = section.partition("</h2>")
            if text and all(evidence in text for evidence in q["evidence"]):
                if words(q["question"]) & (words(heading) - words(text)):
                    under_such_a_heading.append(q["id"])

    assert len(under_such_a_heading) >= 3


def test_the_file_holds_no_expected_quotes():
    assert [q["id"] for q in QUESTIONS if "expected_quotes" in q or "needs_attention" in q] == []
