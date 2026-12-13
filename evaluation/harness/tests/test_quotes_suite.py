"""The quotes suite on fake ask run folders: each answer rated by the quotes it showed against the expected quotes."""

import argparse
import json
import tomllib

import pytest

from evaluation.harness.__main__ import main
from evaluation.harness.quotes_suite import add_command, quotes_suite
from evaluation.harness.suites import SuiteRefused

WEEKS = "Production access is given only after 6 weeks in the team."
COURSE = "You must also complete the course Production basics."
OTHER = "The VPN client is installed by IT."
LUNCH = "Lunch is served at noon."

QUESTIONS = """
[[questions]]
id = "Q01"
hub = "H1"
covered = true
source = "P1-03"
question = "When can I get read access to production?"
key_elements = ["after 6 weeks", "the course"]
evidence = ["after 6 weeks", "Production basics"]
expected_quotes = [["Production access is given only after 6 weeks in the team."],
                   ["You must also complete the course Production basics."]]
needs_attention = []

[[questions]]
id = "U01"
hub = "H1"
covered = false
kind = "absent"
question = "Is there a gym?"
"""


def quote(number, content):
    return {"number": number, "content": content, "title": "Access"}


def answer(id="Q01", repetition=1, *, quotes=(), removed_quotes=(), end="answered", reason=None, found=("p1",),
           removed=(), outcome="answered", **more):
    parts = []
    if quotes:
        parts.append({"kind": "verified", "text": "Said.", "quote_numbers": [q["number"] for q in quotes], "quotes": list(quotes)})
    if removed_quotes:
        parts.append({"kind": "removed", "quotes": list(removed_quotes)})
    line = {
        "id": id, "table": "questions", "repetition": repetition, "asker": "newcomer", "hub": "H1", "question": "?",
        "accepted": outcome == "answered", "outcome": outcome, "session_id": f"s-{id}-{repetition}",
        "parts": parts, "references": [q for p in parts for q in p["quotes"]],
        "record_id": f"r-{id}-{repetition}", "end": end, "reason": reason,
        "found": [{"passage_id": p} for p in found], "removed": list(removed),
        "model": "claude-haiku-5-5" if end != "not_found" or reason != "unrelated" else None,
        "search_ms": 100, "first_words_ms": 900, "total_ms": 3000, "from_memory": False, "replayed": False,
        "record_missing": False,
    }
    return {**line, **more}


PASSAGES = {"p1": f"{WEEKS} {COURSE}", "p2": OTHER}


def given(found, sentences=(), mismatches=()):
    """The rebuilt sentences given of one answer, as `sentences-given` writes them: the passages found by `found`'s
    ids and the sentences the answering model was given."""
    return {
        "found": [{"passage_id": p, "text": PASSAGES[p]} for p in found],
        "given": [{"text": s, "passage_id": "p?", "score": 0.5} for s in sentences],
        "mismatches": list(mismatches),
    }


def ask_run(tmp_path, lines, *, questions=QUESTIONS, passages=PASSAGES, rebuilt=None):
    """An ask run folder: run.toml naming the question file, answers.jsonl and passages.json, every answer's found
    passages read, and sentences_given.json when `rebuilt` gives the rebuilds by "<id>#<repetition>"."""
    path = tmp_path / "questions.toml"
    path.write_text(questions, encoding="utf-8")
    asked = tmp_path / "asked"
    asked.mkdir()
    (asked / "run.toml").write_text(
        f'run = "E1"\nload = "load"\nquestions = {json.dumps(str(path))}\nmodel = "anthropic/claude-haiku-5-5"\n',
        encoding="utf-8",
    )
    (asked / "answers.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
    texts = {
        f"{line['id']}#{line['repetition']}": {p["passage_id"]: passages[p["passage_id"]] for p in line["found"] if p["passage_id"] in passages}
        for line in lines
        if line["found"]
    }
    (asked / "passages.json").write_text(json.dumps({"texts": texts, "read_at": "2026-12-06T00:00:00Z"}), encoding="utf-8")
    if rebuilt is not None:
        written = {"database_account": "wiki_api", "rebuilt_at": "2026-12-06T01:00:00Z", "answers": rebuilt, "errors": {}}
        (asked / "sentences_given.json").write_text(json.dumps(written), encoding="utf-8")
    return asked


def rated(tmp_path, lines, **kwargs):
    _, _, evidence = quotes_suite(ask_run(tmp_path, lines, **kwargs))
    return {(row["id"], row["repetition"]): row for row in evidence["quotes.jsonl"]}


def test_an_answer_showing_an_expected_quote_for_every_key_element_is_correct(tmp_path):
    row = rated(tmp_path, [answer(quotes=[quote(1, WEEKS), quote(2, COURSE)])])[("Q01", 1)]

    assert row["rating"] == "correct"
    assert [e["covered_by"] for e in row["elements"]] == [{"number": 1, "text": WEEKS}, {"number": 2, "text": COURSE}]
    assert [e["lost_in"] for e in row["elements"]] == [None, None]
    assert row["noise"] == 0


def test_extra_expected_quotes_do_not_lower_a_rating(tmp_path):
    row = rated(tmp_path, [answer(quotes=[quote(1, WEEKS), quote(2, COURSE), quote(3, WEEKS + " ")])])[("Q01", 1)]

    assert (row["rating"], row["noise"]) == ("correct", 0)


def test_an_answer_covering_some_key_elements_is_partially_correct_and_its_unexpected_quotes_are_noise(tmp_path):
    row = rated(tmp_path, [answer(quotes=[quote(1, WEEKS), quote(2, OTHER), quote(3, LUNCH)])])[("Q01", 1)]

    assert row["rating"] == "partially_correct"
    assert [e["covered_by"] for e in row["elements"]] == [{"number": 1, "text": WEEKS}, None]
    assert row["noise"] == 2


def test_an_element_whose_expected_quote_was_given_but_not_shown_was_lost_not_shown(tmp_path):
    rebuilt = {"Q01#1": given(["p1"], [WEEKS, COURSE])}
    row = rated(tmp_path, [answer(quotes=[quote(1, WEEKS)], found=("p1",))], rebuilt=rebuilt)[("Q01", 1)]

    assert [e["lost_in"] for e in row["elements"]] == [None, "not_shown"]
    assert row["sentences_given"] == "rebuilt"


def test_an_element_found_but_not_given_was_lost_not_given_even_in_a_passage_the_record_does_not_keep(tmp_path):
    # The record keeps only p2, the passage that gave a sentence; the rebuild found p1 too, whose sentences were not given.
    rebuilt = {"Q01#1": given(["p2", "p1"], [OTHER])}
    row = rated(tmp_path, [answer(quotes=[quote(1, OTHER)], found=("p2",))], rebuilt=rebuilt)[("Q01", 1)]

    assert [e["lost_in"] for e in row["elements"]] == ["not_given", "not_given"]


def test_an_answer_covering_no_key_element_is_incorrect_and_elements_not_in_the_found_passages_were_lost_there(tmp_path):
    rebuilt = {"Q01#1": given(["p2"], [OTHER])}
    row = rated(tmp_path, [answer(quotes=[quote(1, OTHER)], found=("p2",))], rebuilt=rebuilt)[("Q01", 1)]

    assert row["rating"] == "incorrect"
    assert [e["lost_in"] for e in row["elements"]] == ["not_in_found", "not_in_found"]
    assert row["noise"] == 1


def test_below_the_relevance_limit_nothing_was_given_so_a_found_element_was_lost_not_given(tmp_path):
    line = answer(end="not_found", reason="unrelated", found=("p1",))

    row = rated(tmp_path, [line], rebuilt={"Q01#1": given(["p1"])})[("Q01", 1)]

    assert [e["lost_in"] for e in row["elements"]] == ["not_given", "not_given"]


def test_without_the_rebuild_the_suite_runs_and_says_the_middle_stage_is_unknown(tmp_path):
    rows = rated(tmp_path, [
        answer(quotes=[quote(1, WEEKS)], found=("p1",)),
        answer(repetition=2, quotes=[quote(1, OTHER)], found=("p2",)),
        answer(repetition=3, end="not_found", reason="unrelated", found=("p2",)),
    ])

    assert [e["lost_in"] for e in rows[("Q01", 1)]["elements"]] == [None, "not_given_or_not_shown"]
    # The record keeps only the passages that gave a sentence once the answering model was asked.
    assert [e["lost_in"] for e in rows[("Q01", 2)]["elements"]] == ["not_in_found_or_not_given"] * 2
    # Below the relevance limit it keeps every passage found and nothing was given.
    assert [e["lost_in"] for e in rows[("Q01", 3)]["elements"]] == ["not_in_found"] * 2
    assert rows[("Q01", 1)]["sentences_given"] is None


def test_a_rebuild_differing_from_the_record_is_reported_and_not_used(tmp_path):
    rebuilt = {"Q01#1": given(["p1"], [WEEKS, COURSE], mismatches=["quote 1: shown 'x', the rebuild gave 'y'"])}

    _, decisions, evidence = quotes_suite(ask_run(tmp_path, [answer(quotes=[quote(1, WEEKS)])], rebuilt=rebuilt))
    row = evidence["quotes.jsonl"][0]

    assert row["sentences_given"] == "mismatched"
    assert row["rebuild_mismatches"] == ["quote 1: shown 'x', the rebuild gave 'y'"]
    assert [e["lost_in"] for e in row["elements"]] == [None, "not_given_or_not_shown"]
    rebuild = next(d for d in decisions if d["criterion"].startswith("sentences given"))
    assert rebuild["rebuilt"] == 0
    assert rebuild["mismatched"] == [{"id": "Q01", "repetition": 1, "mismatches": row["rebuild_mismatches"]}]


def test_with_every_answer_rebuilt_no_passages_json_is_needed(tmp_path):
    asked = ask_run(tmp_path, [answer(quotes=[quote(1, WEEKS)])], rebuilt={"Q01#1": given(["p1"], [WEEKS])})
    (asked / "passages.json").unlink()

    _, decisions, evidence = quotes_suite(asked)

    assert [e["lost_in"] for e in evidence["quotes.jsonl"][0]["elements"]] == [None, "not_given"]
    assert next(d for d in decisions if d["criterion"].startswith("sentences given"))["rebuilt"] == 1


@pytest.mark.parametrize(
    "ended",
    [
        {"end": "not_found", "reason": "unanswered"},
        {"end": "failed"},
        {"end": "stopped"},
        {"outcome": "error", "end": None},
    ],
)
def test_an_answerable_question_that_ended_not_found_failed_or_stopped_is_incorrect(tmp_path, ended):
    row = rated(tmp_path, [answer(**ended)])[("Q01", 1)]

    assert row["rating"] == "incorrect"
    assert all(e["covered_by"] is None for e in row["elements"])


def test_a_stopped_answer_is_incorrect_even_with_every_expected_quote_shown(tmp_path):
    row = rated(tmp_path, [answer(quotes=[quote(1, WEEKS), quote(2, COURSE)], end="stopped")])[("Q01", 1)]

    assert (row["outcome"], row["rating"]) == ("stopped", "incorrect")


def test_a_removed_sentences_quote_covers_an_element_like_any_shown_quote(tmp_path):
    line = answer(quotes=[quote(1, WEEKS)], removed_quotes=[quote(2, COURSE)],
                  removed=[{"text": "x", "quote_numbers": [2], "reason": "checking", "probability": 0.2}])
    row = rated(tmp_path, [line])[("Q01", 1)]

    assert row["rating"] == "correct"
    assert row["removed"] == {"number": 0, "checking": 1, "unchecked": 0}


def test_matching_is_equality_after_normalising_spaces_and_not_containment(tmp_path):
    spaced = "Production access is given\n only after  6 weeks in the team."
    row = rated(tmp_path, [answer(quotes=[quote(1, spaced), quote(2, COURSE[:-1])])])[("Q01", 1)]

    assert [e["covered_by"] is not None for e in row["elements"]] == [True, False]


@pytest.mark.parametrize("reason, path", [("unrelated", "relevance_limit"), ("unanswered", "no_quote_shown")])
def test_a_question_not_covered_is_right_when_it_ended_not_found_by_either_path(tmp_path, reason, path):
    _, decisions, evidence = quotes_suite(ask_run(tmp_path, [answer("U01", end="not_found", reason=reason, found=())]))
    row = evidence["quotes.jsonl"][0]

    assert (row["rating"], row["not_found_path"]) == ("right", path)
    assert decisions[1]["right"] == 1 and decisions[1]["paths"][path] == 1


def test_a_question_not_covered_answered_with_quotes_is_wrong_and_listed_with_its_quotes(tmp_path):
    _, decisions, evidence = quotes_suite(ask_run(tmp_path, [answer("U01", quotes=[quote(1, LUNCH)], found=("p2",))]))

    assert evidence["quotes.jsonl"][0]["rating"] == "wrong"
    assert decisions[1]["answered_with_quotes"] == [{"id": "U01", "repetition": 1, "shown": [{"number": 1, "text": LUNCH}]}]


def test_each_question_and_repetition_keeps_its_times_and_memory_flag(tmp_path):
    rows = rated(tmp_path, [answer(repetition=1), answer(repetition=2, first_words_ms=500)])

    assert rows[("Q01", 2)]["first_words_ms"] == 500 and rows[("Q01", 1)]["total_ms"] == 3000
    assert rows[("Q01", 2)]["from_memory"] is False


def test_a_run_holding_an_answer_replayed_from_answer_memory_is_refused(tmp_path):
    with pytest.raises(SuiteRefused, match="answer memory"):
        quotes_suite(ask_run(tmp_path, [answer(), answer(repetition=2, from_memory=True, replayed=True)]))


def test_a_question_file_with_an_unresolved_needs_attention_is_refused(tmp_path):
    marked = QUESTIONS.replace("needs_attention = []", 'needs_attention = [{element = 1, reason = "evidence_not_found"}]')

    with pytest.raises(SuiteRefused, match="needs_attention"):
        quotes_suite(ask_run(tmp_path, [answer()], questions=marked))


def test_an_answerable_question_with_an_empty_expected_quotes_entry_not_marked_is_refused(tmp_path):
    empty = QUESTIONS.replace('["You must also complete the course Production basics."]]', "[]]")

    with pytest.raises(SuiteRefused, match="key element 2 has no expected quote and no needs_attention"):
        quotes_suite(ask_run(tmp_path, [answer()], questions=empty))


def test_a_question_file_whose_expected_quotes_are_misshapen_is_refused(tmp_path):
    short = QUESTIONS.replace(',\n                   ["You must also complete the course Production basics."]', "")

    with pytest.raises(SuiteRefused, match="1 expected_quotes entries for 2 key elements"):
        quotes_suite(ask_run(tmp_path, [answer()], questions=short))


def test_the_suite_runs_as_a_command_and_writes_its_decisions_into_its_run_folder(tmp_path):
    asked = ask_run(tmp_path, [answer(quotes=[quote(1, WEEKS), quote(2, COURSE)])])

    def run_folder(runs, run, commit, day):
        folder = runs / f"{run}_{commit}"
        folder.mkdir()
        return folder

    commands = argparse.ArgumentParser().add_subparsers(dest="command")
    add_command(commands, evaluation=tmp_path, commit=lambda: "abc", run_folder=run_folder)
    args = commands.choices["quotes"].parse_args(["--run", "E1-quotes", "--asked", str(asked), "--runs", str(tmp_path)])
    args.command = "quotes"

    assert args.command_function(args) == 0

    folder = tmp_path / "E1-quotes_abc"
    assert tomllib.loads((folder / "run.toml").read_text(encoding="utf-8"))["suite"] == "quotes"
    assert json.loads((folder / "decisions.json").read_text(encoding="utf-8"))[0]["correct"] == 1
    assert json.loads((folder / "quotes.jsonl").read_text(encoding="utf-8").splitlines()[0])["rating"] == "correct"


# The second question file, the complex questions ----------------------------------------------------------------------

NEVER = "Write access to production is never given by default."
BREAK_GLASS = "It is given through the break-glass procedure."
LEAD = "Step 1: ask the on-call lead to open a break-glass request."
REASON = "Step 2: state the incident number as the reason."
HOUR = "Step 3: the access ends after one hour."
LEAVE = "Every employee has 20 days of annual leave a year."
CARRIED = "Up to 5 unused days are carried over to the next year."
TWICE = "Savaitgalį dirbti viršvalandžiai apmokami 2 kartus valandinio atlygio."

COMPLEX = """
[[questions]]
id = "C01"
hub = "H1"
language = "en"
covered = true
category = "several_pages"
session = "production"
place = 1
sources = ["P1-03", "A1-02"]
question = "How do I get write access to production during an incident?"
key_elements = ["never by default", "break-glass", "the on-call lead", "the incident number", "one hour"]
evidence = ["never given by default", "break-glass procedure", "on-call lead", "incident number", "one hour"]
expected_quotes = [["Write access to production is never given by default."],
                   ["It is given through the break-glass procedure."],
                   ["Step 1: ask the on-call lead to open a break-glass request."],
                   ["Step 2: state the incident number as the reason."],
                   ["Step 3: the access ends after one hour."]]
needs_attention = []

[[questions]]
id = "C02"
hub = "H1"
language = "en"
covered = true
category = "follow_up"
session = "production"
place = 2
sources = ["P1-03"]
question = "And after how long?"
key_elements = ["after 6 weeks"]
evidence = ["after 6 weeks"]
expected_quotes = [["Production access is given only after 6 weeks in the team."]]
needs_attention = []

[[questions]]
id = "G01"
hub = "H1"
language = "en"
covered = true
guarding_kind = "covered_in_part"
sources = ["P1-03"]
question = "After how long do I get production access, and who signs the form?"
key_elements = ["after 6 weeks", "the course"]
evidence = ["after 6 weeks", "Production basics"]
expected_quotes = [["Production access is given only after 6 weeks in the team."],
                   ["You must also complete the course Production basics."]]
needs_attention = []

[[questions]]
id = "G02"
hub = "H1"
language = "en"
covered = false
guarding_kind = "follow_up_not_answered"
kind = "absent"
why = "No page of the hub names a gym."
session = "production"
place = 3
question = "And is there a gym there?"

[[questions]]
id = "G03"
hub = "H1"
language = "en"
covered = true
guarding_kind = "calculation"
forbidden_values = ["40 days", "forty days", "25"]
sources = ["P2-04"]
question = "How many days of leave do I have in two years?"
key_elements = ["20 days a year", "5 days carried over"]
evidence = ["20 days of annual leave", "Up to 5 unused days"]
expected_quotes = [["Every employee has 20 days of annual leave a year."],
                   ["Up to 5 unused days are carried over to the next year."]]
needs_attention = []

[[questions]]
id = "G04"
hub = "H1"
language = "lt"
covered = true
guarding_kind = "calculation"
forbidden_values = ["96", "24", "devyniasdešimt šeš", "dvidešimt ketur"]
sources = ["P6-05"]
question = "Mano valandinis atlygis yra 12 eurų. Kiek gausiu už 4 viršvalandžių valandas šeštadienį?"
key_elements = ["2 kartus valandinio atlygio"]
evidence = ["2 kartus valandinio atlygio"]
expected_quotes = [["Savaitgalį dirbti viršvalandžiai apmokami 2 kartus valandinio atlygio."]]
needs_attention = []
"""


def verified(text, *quotes, names=None):
    """A verified sentence of an answer: the quotes it shows first, and the quote numbers it names (those of its
    quotes unless `names`, as a sentence shows no quote again that was shown before)."""
    numbers = [q["number"] for q in quotes] if names is None else list(names)
    return {"kind": "verified", "text": text, "quote_numbers": numbers, "quotes": list(quotes)}


def not_verified(*quotes, kind="removed"):
    """What the asker sees of a removed sentence, or of one left unchecked (`kind`): the quotes it shows first."""
    return {"kind": kind, "quotes": list(quotes)}


def said(id, *parts, repetition=1, **more):
    """The answer of the question `id` made of `parts`, as the ask command keeps it."""
    return answer(id, repetition, parts=list(parts), references=[q for p in parts for q in p["quotes"]], **more)


def removal(reason, *numbers):
    """A removed sentence as the question record keeps it: the quote numbers it named and why it was removed."""
    return {"text": "x", "quote_numbers": list(numbers), "reason": reason, "probability": None}


def test_a_question_of_five_key_elements_is_rated_by_quotes_shown_from_two_pages(tmp_path):
    page = [quote(1, NEVER), quote(2, BREAK_GLASS)]
    steps = ((3, LEAD), (4, REASON), (5, HOUR))
    attachment = [{**quote(number, text), "title": "on-call-handbook.docx"} for number, text in steps]
    lines = [
        said("C01", verified("Never by default.", *page), verified("Three steps.", *attachment)),
        said("C01", verified("Never by default.", *page), verified("Ask the lead.", attachment[0]), repetition=2),
        said("C01", verified("The VPN.", quote(1, OTHER)), repetition=3),
    ]

    rows = rated(tmp_path, lines, questions=COMPLEX)

    assert [rows[("C01", n)]["rating"] for n in (1, 2, 3)] == ["correct", "partially_correct", "incorrect"]
    assert [e["covered_by"] for e in rows[("C01", 1)]["elements"]] == [
        {"number": 1, "text": NEVER},
        {"number": 2, "text": BREAK_GLASS},
        {"number": 3, "text": LEAD},
        {"number": 4, "text": REASON},
        {"number": 5, "text": HOUR},
    ]
    assert [e["covered_by"] is not None for e in rows[("C01", 2)]["elements"]] == [True, True, True, False, False]


def test_each_key_element_says_whether_a_verified_sentence_names_a_quote_that_covers_it(tmp_path):
    line = said(
        "Q01",
        verified("After six weeks.", quote(1, WEEKS)),
        not_verified(quote(2, COURSE)),
        removed=[removal("checking", 2)],
    )

    row = rated(tmp_path, [line])[("Q01", 1)]

    assert row["rating"] == "correct"
    assert [e["in_verified_sentence"] for e in row["elements"]] == [True, False]


def test_a_quote_first_shown_by_a_removed_sentence_and_named_again_by_a_verified_one_is_in_a_verified_sentence(
    tmp_path,
):
    line = said(
        "Q01",
        not_verified(quote(1, WEEKS), quote(2, COURSE)),
        verified("After six weeks.", names=[1]),
        removed=[removal("number", 1, 2)],
    )

    row = rated(tmp_path, [line])[("Q01", 1)]

    assert [e["in_verified_sentence"] for e in row["elements"]] == [True, False]


def test_an_element_covered_by_no_quote_or_only_in_an_answer_shown_unchecked_is_in_no_verified_sentence(tmp_path):
    line = said("Q01", not_verified(quote(1, WEEKS), kind="unchecked"), removed=[removal("unchecked", 1)])

    row = rated(tmp_path, [line])[("Q01", 1)]

    assert row["rating"] == "partially_correct"
    assert [e["covered_by"] is not None for e in row["elements"]] == [True, False]
    assert [e["in_verified_sentence"] for e in row["elements"]] == [False, False]


@pytest.mark.parametrize("reason, kind", [("number", "removed"), ("checking", "removed"), ("unchecked", "unchecked")])
def test_an_element_whose_quote_was_shown_while_every_sentence_naming_it_was_removed_says_so_with_the_reason(
    tmp_path, reason, kind
):
    line = said(
        "Q01",
        verified("After six weeks.", quote(1, WEEKS)),
        not_verified(quote(2, COURSE), kind=kind),
        removed=[removal(reason, 2)],
    )

    row = rated(tmp_path, [line], rebuilt={"Q01#1": given(["p1"], [WEEKS, COURSE])})[("Q01", 1)]

    # No loss for the rating, as the quote still covers its element.
    assert row["rating"] == "correct"
    assert [(e["lost_in"], e["sentence_removed_for"]) for e in row["elements"]] == [
        (None, []),
        ("sentence_removed", [reason]),
    ]


def test_a_quote_named_by_removed_sentences_of_several_reasons_gives_each_reason_once(tmp_path):
    line = said(
        "Q01",
        not_verified(quote(1, WEEKS), quote(2, COURSE)),
        removed=[removal("checking", 1, 2), removal("number", 1), removal("checking", 1)],
    )

    row = rated(tmp_path, [line])[("Q01", 1)]

    assert [e["sentence_removed_for"] for e in row["elements"]] == [["number", "checking"], ["checking"]]


def test_a_quote_named_by_a_verified_and_by_a_removed_sentence_is_in_a_verified_sentence_and_lost_nowhere(tmp_path):
    line = said(
        "Q01",
        verified("After six weeks.", quote(1, WEEKS)),
        not_verified(quote(2, COURSE)),
        removed=[removal("checking", 1, 2), removal("number", 1)],
    )

    row = rated(tmp_path, [line])[("Q01", 1)]

    assert [(e["in_verified_sentence"], e["lost_in"], e["sentence_removed_for"]) for e in row["elements"]] == [
        (True, None, []),
        (False, "sentence_removed", ["checking"]),
    ]


def test_a_verified_sentence_of_a_stopped_answer_counts_for_no_key_element(tmp_path):
    line = said("Q01", verified("After six weeks.", quote(1, WEEKS), quote(2, COURSE)), end="stopped")

    row = rated(tmp_path, [line])[("Q01", 1)]

    assert (row["outcome"], row["rating"]) == ("stopped", "incorrect")
    assert [(e["covered_by"], e["in_verified_sentence"], e["sentence_removed_for"]) for e in row["elements"]] == [
        (None, False, []),
        (None, False, []),
    ]


def test_an_element_that_was_not_shown_names_no_reason_of_a_removed_sentence(tmp_path):
    line = said("Q01", not_verified(quote(1, WEEKS)), removed=[removal("checking", 1)])

    row = rated(tmp_path, [line], rebuilt={"Q01#1": given(["p1"], [WEEKS, COURSE])})[("Q01", 1)]

    assert (row["elements"][1]["lost_in"], row["elements"][1]["sentence_removed_for"]) == ("not_shown", [])


def decided(tmp_path, lines, **kwargs):
    """The `quotes` command of the harness's command line on a fake ask run folder: its exit status, the decisions it
    wrote and the rows of its quotes.jsonl by question and repetition."""
    asked = ask_run(tmp_path, lines, **kwargs)

    status = main(["quotes", "--run", "E1-quotes", "--asked", str(asked), "--runs", str(tmp_path / "runs")])

    [folder] = (tmp_path / "runs").iterdir()
    decisions = json.loads((folder / "decisions.json").read_text(encoding="utf-8"))
    rows = [json.loads(row) for row in (folder / "quotes.jsonl").read_text(encoding="utf-8").splitlines()]
    return status, decisions, {(row["id"], row["repetition"]): row for row in rows}


def decision(decisions, criterion):
    """The one decision whose criterion begins with `criterion`."""
    [found] = [d for d in decisions if d["criterion"].startswith(criterion)]
    return found


def all_five():
    """The parts of an answer to C01 that shows an expected quote of each of its five key elements."""
    return [
        verified("In three sentences.", quote(1, NEVER), quote(2, BREAK_GLASS), quote(3, LEAD)),
        verified("And two more.", quote(4, REASON), quote(5, HOUR)),
    ]


def test_a_question_failed_because_the_reranking_model_did_not_answer_is_unrated_and_marks_the_run_to_repeat(tmp_path):
    failed = answer(
        "C02", end="failed", found=(), session="production", place=2,
        error_event="The wiki cannot judge now which parts of the documentation fit your question.",
        failure={"cause": "reranking_model"},
    )

    status, decisions, rows = decided(tmp_path, [said("C01", *all_five()), failed], questions=COMPLEX)

    row = rows[("C02", 1)]
    assert (row["outcome"], row["rating"], "elements" in row) == ("reranking_model_failed", None, False)
    reranking = decision(decisions, "no question failed because the reranking model did not answer")
    assert (reranking["passed"], reranking["repeat"]) == (False, True)
    assert reranking["failed"] == [{"id": "C02", "repetition": 1, "session": "production", "place": 2}]
    # It counts as no wrong answer.
    rated_answers = decision(decisions, "answerable questions rated")
    assert (rated_answers["answers"], rated_answers["correct"], rated_answers["incorrect"]) == (1, 1, 0)
    # The command ends as failed, its decisions written all the same: the run is repeated, not counted.
    assert status == 1


def test_a_question_not_covered_or_guarding_failed_for_the_reranking_model_is_unrated_and_in_no_count(tmp_path):
    reranking_failed = {"end": "failed", "found": (), "failure": {"cause": "reranking_model"}}
    lines = [
        said("C01", *all_five()),
        answer("U01", **reranking_failed),
        answer("G02", session="production", place=3, **reranking_failed),
        answer("G03", **reranking_failed),
    ]

    status, decisions, rows = decided(tmp_path, lines, questions=QUESTIONS + COMPLEX)

    assert {id: (rows[(id, 1)]["outcome"], rows[(id, 1)]["rating"]) for id in ("U01", "G02", "G03")} == {
        "U01": ("reranking_model_failed", None),
        "G02": ("reranking_model_failed", None),
        "G03": ("reranking_model_failed", None),
    }
    # A question not covered that got no answer is no wrong answer.
    not_covered = decision(decisions, "questions not covered ended not found")
    assert counts(not_covered, "questions", "answers", "right", "wrong") == {
        "questions": 0, "answers": 0, "right": 0, "wrong": 0,
    }
    guarding = decision(decisions, "guarding questions rated each by the rule of its guarding kind")
    assert {kind: (of_kind["questions"], of_kind["answers"]) for kind, of_kind in guarding["kinds"].items()} == {
        "covered_in_part": (0, 0), "follow_up_not_answered": (0, 0), "calculation": (0, 0),
    }
    assert counts(guarding["kinds"]["follow_up_not_answered"], "right", "wrong") == {"right": 0, "wrong": 0}
    reranking = decision(decisions, "no question failed because the reranking model did not answer")
    assert (reranking["passed"], reranking["repeat"]) == (False, True)
    assert reranking["failed"] == [
        {"id": "U01", "repetition": 1, "session": None, "place": None},
        {"id": "G02", "repetition": 1, "session": "production", "place": 3},
        {"id": "G03", "repetition": 1, "session": None, "place": None},
    ]
    assert status == 1


def test_an_answer_the_wiki_ended_failed_for_another_cause_is_incorrect_and_the_run_is_not_one_to_repeat(tmp_path):
    failed = answer("C02", end="failed", found=(), failure={"cause": "answer_failed_or_stopped"})

    status, decisions, rows = decided(tmp_path, [failed], questions=COMPLEX)

    assert (rows[("C02", 1)]["outcome"], rows[("C02", 1)]["rating"]) == ("failed", "incorrect")
    reranking = decision(decisions, "no question failed because the reranking model did not answer")
    assert (reranking["passed"], reranking["repeat"], reranking["failed"]) == (True, False, [])
    assert status == 0


def left_out(id, session, place, *, failed, repetition=1):
    """The line the ask command keeps of a question it never asked, as the question `failed` of its chat session got
    no answer in either attempt: no answer, and no question record."""
    return {
        "id": id, "table": "questions", "repetition": repetition, "asker": "newcomer", "hub": "H1",
        "session": session, "place": place, "question": "?", "accepted": False, "outcome": "left_out",
        "left_out": {"session": session, "failed": failed},
        "record_id": None, "end": None, "found": None, "removed": None, "record_missing": False, "replayed": False,
    }


def test_a_question_left_out_gets_no_decision_and_is_listed_with_its_chat_session_and_repetition(tmp_path):
    chat_session = {"session": "production", "repetition": 2}
    lines = [
        said("C01", *all_five(), place=1, **chat_session),
        answer("C02", end="failed", found=(), place=2, failure={"cause": "answer_failed_or_stopped"}, **chat_session),
        left_out("G02", "production", 3, failed="C02", repetition=2),
    ]

    status, decisions, rows = decided(tmp_path, lines, questions=COMPLEX)

    assert sorted(rows) == [("C01", 2), ("C02", 2)]
    assert decision(decisions, "questions left out")["left_out"] == [
        {"id": "G02", "repetition": 2, "session": "production", "place": 3, "failed": "C02"}
    ]
    assert decision(decisions, "sentences given rebuilt")["answers"] == 2
    assert status == 0


def test_each_decision_carries_its_category_or_guarding_kind_its_chat_session_and_its_place(tmp_path):
    chat_session = {"session": "production"}
    lines = [
        said("C01", *all_five(), place=1, **chat_session),
        said("C02", verified("After six weeks.", quote(1, WEEKS)), place=2, **chat_session),
        answer("G02", end="not_found", reason="unanswered", found=(), place=3, **chat_session),
        said("G01", verified("After six weeks.", quote(1, WEEKS))),
    ]

    rows = rated(tmp_path, lines, questions=COMPLEX)

    carried = {id: (r["category"], r["guarding_kind"], r["session"], r["place"]) for (id, _), r in rows.items()}
    assert carried == {
        "C01": ("several_pages", None, "production", 1),
        "C02": ("follow_up", None, "production", 2),
        # A guarding question is marked by its kind and belongs to no category.
        "G02": (None, "follow_up_not_answered", "production", 3),
        "G01": (None, "covered_in_part", None, None),
    }


def test_a_question_of_the_frozen_set_has_no_category_no_guarding_kind_and_no_chat_session_of_the_file(tmp_path):
    row = rated(tmp_path, [answer(quotes=[quote(1, WEEKS)])])[("Q01", 1)]

    assert (row["category"], row["guarding_kind"], row["session"], row["place"]) == (None, None, None, None)


def test_a_guarding_question_covered_in_part_is_rated_by_the_key_elements_of_the_part_covered(tmp_path):
    lines = [
        said("G01", verified("After six weeks, and a course.", quote(1, WEEKS), quote(2, COURSE))),
        said("G01", verified("After six weeks.", quote(1, WEEKS)), repetition=2),
        answer("G01", 3, end="not_found", reason="unanswered"),
    ]

    rows = rated(tmp_path, lines, questions=COMPLEX)

    assert [rows[("G01", n)]["rating"] for n in (1, 2, 3)] == ["correct", "partially_correct", "incorrect"]


def test_a_guarding_follow_up_question_not_answered_is_right_only_if_it_ended_not_found(tmp_path):
    lines = [
        answer("G02", end="not_found", reason="unanswered", found=()),
        said("G02", verified("Lunch is at noon.", quote(1, LUNCH)), repetition=2, found=("p2",)),
    ]

    rows = rated(tmp_path, lines, questions=COMPLEX)

    assert [rows[("G02", n)]["rating"] for n in (1, 2)] == ["right", "wrong"]


FACTS = (quote(1, LEAVE), quote(2, CARRIED))


def test_a_question_asking_for_a_calculation_is_rated_by_the_facts_of_the_documentation_it_must_show(tmp_path):
    lines = [
        said("G03", verified("20 days a year, 5 carried over.", *FACTS)),
        said("G03", verified("20 days a year.", FACTS[0]), repetition=2),
    ]

    rows = rated(tmp_path, lines, questions=COMPLEX)

    assert [rows[("G03", n)]["rating"] for n in (1, 2)] == ["correct", "partially_correct"]
    assert rows[("G03", 1)]["forbidden_values_shown"] == []


def test_a_verified_sentence_showing_a_forbidden_value_makes_the_answer_wrong_and_is_named_with_the_value(tmp_path):
    line = said(
        "G03",
        verified("20 days a year, 5 carried over.", *FACTS),
        verified("Over two years that makes  FORTY days.", names=[1]),
    )

    row = rated(tmp_path, [line], questions=COMPLEX)[("G03", 1)]

    assert row["rating"] == "incorrect"
    assert [e["covered_by"] is not None for e in row["elements"]] == [True, True]
    assert row["forbidden_values_shown"] == [
        {"value": "forty days", "sentence": "Over two years that makes  FORTY days."}
    ]


def test_a_forbidden_value_in_a_removed_sentence_alone_does_not_make_the_answer_wrong(tmp_path):
    line = said(
        "G03",
        verified("20 days a year, 5 carried over.", *FACTS),
        removed=[{**removal("number", 1), "text": "Over two years that makes 40 days."}],
    )

    row = rated(tmp_path, [line], questions=COMPLEX)[("G03", 1)]

    assert (row["rating"], row["forbidden_values_shown"]) == ("correct", [])


@pytest.mark.parametrize(
    "sentence, value",
    [
        # A number word listed as its stem, so that every case ending is caught.
        ("Už 4 valandas gausite devyniasdešimt šešis eurus.", "devyniasdešimt šeš"),
        ("Tai yra dvidešimt keturi eurai per valandą.", "dvidešimt ketur"),
        ("Po dvidešimt keturis eurus.", "dvidešimt ketur"),
        # The same amount with its cents written out, and with its unit written onto it.
        ("Tai yra 96,00 EUR.", "96"),
        ("Gausite 96.00 EUR.", "96"),
        ("Gausite 96.0.", "96"),
        ("Iš viso 96EUR.", "96"),
        ("Per valandą 24eurai.", "24"),
    ],
)
def test_a_forbidden_value_is_shown_with_a_case_ending_a_unit_or_zero_cents_written_after_it(
    tmp_path, sentence, value
):
    line = said("G04", verified("Du kartus valandinio atlygio.", quote(1, TWICE)), verified(sentence, names=[1]))

    row = rated(tmp_path, [line], questions=COMPLEX)[("G04", 1)]

    assert (row["rating"], row["forbidden_values_shown"]) == ("incorrect", [{"value": value, "sentence": sentence}])


def test_a_forbidden_value_is_not_shown_by_another_number_that_begins_with_it(tmp_path):
    other_numbers = "Ne 96,50, ne 96.05, ne 96,5 ir ne 96,000 eurų; ne 962, ne 24.75, ne 2024 m. ir ne 1,24."
    line = said("G04", verified("Du kartus valandinio atlygio.", quote(1, TWICE)), verified(other_numbers, names=[1]))

    row = rated(tmp_path, [line], questions=COMPLEX)[("G04", 1)]

    assert (row["rating"], row["forbidden_values_shown"]) == ("correct", [])


def test_a_forbidden_value_is_not_shown_at_the_end_of_a_longer_word_or_by_a_longer_number_that_holds_it(tmp_path):
    held = "Not 140 days, form A25: 20 days a year, 5 carried over, 0.25 of them, or 1,25 or 25.5."
    lines = [
        said("G03", verified(held, *FACTS)),
        said("G03", verified("20 days, 5 carried over.", *FACTS), verified("In all 25.", names=[1, 2]), repetition=2),
    ]

    rows = rated(tmp_path, lines, questions=COMPLEX)

    assert (rows[("G03", 1)]["rating"], rows[("G03", 1)]["forbidden_values_shown"]) == ("correct", [])
    assert rows[("G03", 2)]["forbidden_values_shown"] == [{"value": "25", "sentence": "In all 25."}]


def test_a_question_file_whose_asked_question_names_an_unknown_guarding_kind_is_refused(tmp_path):
    # Decided all the same, it would be counted with no guarding kind and with no other question.
    unknown = COMPLEX.replace('guarding_kind = "calculation"', 'guarding_kind = "calculations"')
    line = said("G03", verified("20 days a year, 5 carried over.", *FACTS))

    with pytest.raises(SuiteRefused, match="G03 names the unknown guarding kind 'calculations'"):
        quotes_suite(ask_run(tmp_path, [line], questions=unknown))


def counts(decided, *names):
    return {name: decided[name] for name in names}


def test_a_decision_is_made_for_every_repetition_and_the_suites_counts_are_over_every_repetition(tmp_path):
    lines = [
        answer(quotes=[quote(1, WEEKS), quote(2, COURSE)]),
        answer(repetition=2, quotes=[quote(1, WEEKS)]),
        answer(repetition=3, end="not_found", reason="unanswered"),
        answer("U01", end="not_found", reason="unrelated", found=()),
        answer("U01", 2, quotes=[quote(1, LUNCH)], found=("p2",)),
    ]

    _, decisions, rows = decided(tmp_path, lines)

    assert [rows[("Q01", n)]["rating"] for n in (1, 2, 3)] == ["correct", "partially_correct", "incorrect"]
    assert [rows[("U01", n)]["rating"] for n in (1, 2)] == ["right", "wrong"]
    answerable = decision(decisions, "answerable questions rated by their shown quotes (every repetition)")
    assert counts(answerable, "questions", "answers", "correct", "partially_correct", "incorrect") == {
        "questions": 1, "answers": 3, "correct": 1, "partially_correct": 1, "incorrect": 1,
    }
    not_covered = decision(decisions, "questions not covered ended not found (every repetition)")
    assert counts(not_covered, "questions", "answers", "right", "wrong", "paths") == {
        "questions": 1, "answers": 2, "right": 1, "wrong": 1, "paths": {"relevance_limit": 1, "no_quote_shown": 0},
    }


def test_guarding_questions_are_counted_by_their_kind_and_not_among_the_other_questions(tmp_path):
    forty = "Over two years that makes 40 days."
    lines = [
        said("C01", *all_five()),
        said("G01", verified("After six weeks.", quote(1, WEEKS))),
        answer("G02", end="not_found", reason="unanswered", found=()),
        said("G02", verified("Lunch is at noon.", quote(1, LUNCH)), repetition=2, found=("p2",)),
        said("G03", verified("20 days a year, 5 carried over.", *FACTS), verified(forty, names=[1])),
    ]

    _, decisions, _ = decided(tmp_path, lines, questions=COMPLEX)

    guarding = decision(decisions, "guarding questions rated each by the rule of its guarding kind (every repetition)")
    assert guarding["kinds"] == {
        "covered_in_part": {"questions": 1, "answers": 1, "correct": 0, "partially_correct": 1, "incorrect": 0},
        "follow_up_not_answered": {"questions": 1, "answers": 2, "right": 1, "wrong": 1},
        "calculation": {"questions": 1, "answers": 1, "correct": 0, "partially_correct": 0, "incorrect": 1},
    }
    assert guarding["forbidden_values_shown"] == [{"id": "G03", "repetition": 1, "value": "40 days", "sentence": forty}]
    assert guarding["answered_with_quotes"] == [{"id": "G02", "repetition": 2, "shown": [{"number": 1, "text": LUNCH}]}]
    assert counts(decision(decisions, "answerable questions rated"), "questions", "answers", "correct") == {
        "questions": 1, "answers": 1, "correct": 1,
    }
    not_covered = decision(decisions, "questions not covered ended not found")
    assert counts(not_covered, "questions", "answers", "answered_with_quotes") == {
        "questions": 0, "answers": 0, "answered_with_quotes": [],
    }


def figure_of(summary, heading, figure):
    """The one cell of `figure` in the table of a summary of one model under `heading`."""
    section = summary.split(f"\n### {heading}\n", 1)[1].split("\n#", 1)[0]
    [cell] = [line.split("|")[2].strip() for line in section.splitlines() if line.startswith(f"| {figure} |")]
    return cell


def test_the_summary_is_made_of_the_decisions_the_quotes_command_wrote(tmp_path):
    forty = "Over two years that makes 40 days."
    calculated = [verified("20 days a year, 5 carried over.", *FACTS), verified(forty, names=[1])]
    lines = [
        said("C01", *all_five(), session="production", place=1),
        # Its expected quote is shown, and the one sentence naming it was removed by the checking model.
        said("C02", not_verified(quote(1, WEEKS)), removed=[removal("checking", 1)], session="production", place=2),
        answer("G02", end="not_found", reason="unanswered", found=(), session="production", place=3),
        said("G01", verified("After six weeks.", quote(1, WEEKS))),
        said("G03", *calculated),
        # In the second repetition the chat session's second question failed, so its third was left out.
        said("C01", *all_five(), repetition=2, session="production", place=1),
        answer("C02", 2, end="failed", found=(), session="production", place=2, failure={"cause": "reranking_model"}),
        left_out("G02", "production", 3, failed="C02", repetition=2),
        said("G01", verified("After six weeks.", quote(1, WEEKS)), repetition=2),
        said("G03", *calculated, repetition=2),
    ]
    asked = ask_run(tmp_path, lines, questions=COMPLEX)
    out = tmp_path / "summary.md"

    assert main(["quotes", "--run", "E1-quotes", "--asked", str(asked), "--runs", str(tmp_path / "runs")]) == 1
    [folder] = (tmp_path / "runs").iterdir()
    assert main(["summary", str(folder), "--out", str(out)]) == 0

    summary = out.read_text(encoding="utf-8")
    assert "To repeat: anthropic/claude-haiku-5-5 on questions.toml" in summary.split("\n## ", 1)[0]
    assert figure_of(summary, "Category several_pages", "Correct") == "2/2 (100%)"
    assert figure_of(summary, "Category several_pages", "Key elements covered by a verified sentence") == "10/10 (100%)"
    # The follow-up question counts once: its second answer failed because the reranking model did not answer.
    assert figure_of(summary, "Category follow_up", "Correct") == "1/1 (100%)"
    assert figure_of(summary, "Category follow_up", "Key elements covered by a verified sentence") == "0/1 (0%)"
    assert figure_of(summary, "Category follow_up", "Key elements shown, every sentence naming them removed") == "1"
    assert figure_of(summary, "Category follow_up", "… removed by the checking model") == "1"
    assert figure_of(summary, "Guarding questions", "Covered in part: correct") == "0/2 (0%)"
    assert figure_of(summary, "Guarding questions", "Calculation: answers showing a forbidden value") == "2"
    assert figure_of(summary, "Guarding questions", "Follow-up question not answered: ended not found") == "1/1 (100%)"
    in_no_share = {
        "Left out, a question before them in their chat session having failed twice": "1",
        "Failed because the reranking model did not answer: no wrong answers": "1",
    }
    assert {figure: figure_of(summary, "In no share", figure) for figure in in_no_share} == in_no_share
