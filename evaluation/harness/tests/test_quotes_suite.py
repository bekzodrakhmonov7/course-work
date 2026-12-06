"""The quotes suite on fake ask run folders: each answer rated by the quotes it showed against the expected quotes."""

import argparse
import json
import tomllib

import pytest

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
