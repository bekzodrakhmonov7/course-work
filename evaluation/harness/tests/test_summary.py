"""The summary on the decision files of fake quotes runs, through the harness's entry point: per question set, markdown
tables comparing the models, H6 apart, each category and the guarding questions apart, and the figures a candidate is
decided by."""

import argparse
import json

import pytest

from evaluation.harness.__main__ import main
from evaluation.harness.summary import SummaryRefused, add_command, summary

WEEKS = "Production access is given only after 6 weeks in the team."
OTHER = "The VPN client is installed by IT."


UNKNOWN = "unknown"  # a key element not covered, lost at a stage the suite could not tell (`lost_in` null)
REMOVED = "sentence_removed"  # a key element covered by a shown quote, every sentence naming it removed


def row(id, repetition=1, *, hub="H1", covered=True, rating="correct", outcome="answered", path=None, shown=(),
        lost=(None,), noise=0, removed=(0, 0, 0), first_words_ms=1000, total_ms=3000, sentences_given="rebuilt",
        category=None, guarding_kind=None, forbidden=None):
    """A decision of the quotes suite. `lost` says of each key element where it was lost: None (covered, in a verified
    sentence), a stage, UNKNOWN, or (REMOVED, a reason, ...) for the fourth stage."""
    line = {
        "id": id, "repetition": repetition, "hub": hub, "category": category, "guarding_kind": guarding_kind,
        "covered": covered, "outcome": outcome,
        "not_found_path": path, "rating": rating,
        "shown": [{"number": n, "text": t} for n, t in enumerate(shown, start=1)],
        "removed": dict(zip(("number", "checking", "unchecked"), removed)),
        "search_ms": 100, "first_words_ms": first_words_ms, "total_ms": total_ms, "from_memory": False,
        "sentences_given": sentences_given,
    }
    if covered:
        stages = [stage if isinstance(stage, tuple) else (stage,) for stage in lost]
        line["elements"] = [element(number, *stage) for number, stage in enumerate(stages)]
        line["noise"] = noise
    if forbidden is not None:
        line["forbidden_values_shown"] = [{"value": value, "sentence": f"It is {value}."} for value in forbidden]
    return line


def element(number, stage, *removed_for):
    return {
        "element": number,
        "covered_by": {"number": 1, "text": WEEKS} if stage in (None, REMOVED) else None,
        "in_verified_sentence": stage is None,
        "lost_in": None if stage == UNKNOWN else stage,
        "sentence_removed_for": list(removed_for),
    }


def quotes_run(tmp_path, name, rows, *, answering=("anthropic", "claude-haiku-5-5"), model="anthropic/x",
               questions="questions.toml", decisions=()):
    """A quotes run folder (run.toml naming its ask run and its question file, decisions.json, quotes.jsonl) and the
    ask run it read, whose run.toml records each hub's answering model."""
    asked = tmp_path / f"{name}-asked"
    asked.mkdir()
    provider, model_name = answering
    (asked / "run.toml").write_text(
        f'run = "{name}"\nmodel = "default"\n\n[answering_models."H1"]\n'
        f'provider = "{provider}"\nname = "{model_name}"\n',
        encoding="utf-8",
    )
    folder = tmp_path / name
    folder.mkdir()
    (folder / "run.toml").write_text(
        f'run = "{name}"\nsuite = "quotes"\nasked = {json.dumps(str(asked))}\nmodel = "{model}"\n'
        f"questions = {json.dumps(str(tmp_path / questions))}\n",
        encoding="utf-8",
    )
    (folder / "decisions.json").write_text(json.dumps(list(decisions)), encoding="utf-8")
    (folder / "quotes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return folder


def table(markdown, heading="All hubs but H6", *, of="questions.toml"):
    """The figures of the table under `heading` in the part of the question set `of`: {figure: [one cell per model]}."""
    cells = cells_of(markdown, heading, of=of)
    return {cells[0][0]: cells[0][1:], **{c[0]: c[1:] for c in cells[2:]}}


def cells_of(markdown, heading, *, of):
    """The cells of each line of the table under `heading` in the part of the question set `of`."""
    part = markdown.split(f"\n## Question set {of}\n", 1)[1].split("\n## ", 1)[0]
    section = part.split(f"\n### {heading}\n", 1)[1].split("\n#", 1)[0]
    lines = [line for line in section.splitlines() if line.startswith("|")]
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in lines]


def decided_by(markdown, model, *, of="questions.toml"):
    """The figures a candidate is decided by of `model` on the question set `of`: the columns, and by what they are
    of and the figure, the cells: every repetition, each repetition, the spread."""
    cells = cells_of(markdown, f"The figures a candidate is decided by: {model}", of=of)
    return cells[0][2:], {(c[0], c[1]): c[2:] for c in cells[2:]}


def written(tmp_path, *folders):
    """The summary the `summary` command writes of the quotes runs `folders`."""
    out = tmp_path / "summary.md"
    assert main(["summary", *map(str, folders), "--out", str(out)]) == 0
    return out.read_text(encoding="utf-8")


def haiku(tmp_path):
    """Three repetitions; four answerable questions (one in H6) and two not covered."""
    rows = []
    for repetition in (1, 2, 3):
        rows += [
            row("Q01", repetition, shown=[WEEKS], first_words_ms=1000 * repetition, total_ms=2000 * repetition),
            row("Q02", repetition, rating="partially_correct", lost=(None, "not_shown"), shown=[WEEKS, OTHER],
                noise=1, removed=(1, 2, 0)),
            row("Q03", repetition, rating="incorrect" if repetition == 1 else "partially_correct",
                outcome="not_found" if repetition == 1 else "answered",
                path="no_quote_shown" if repetition == 1 else None, lost=("not_in_found", "not_given")),
            row("Q41", repetition, hub="H6", rating="incorrect", lost=("not_in_found",)),
            row("U01", repetition, covered=False, rating="right", outcome="not_found", path="relevance_limit"),
            row("U02", repetition, covered=False, rating="wrong", shown=[OTHER], removed=(0, 0, 1)),
        ]
    return quotes_run(tmp_path, "E1-haiku", rows)


def qwen(tmp_path):
    """One repetition: every answerable question correct."""
    rows = [row("Q01", shown=[WEEKS]), row("Q02", lost=(None, None), shown=[WEEKS]), row("Q03"),
            row("Q41", hub="H6", shown=[WEEKS]),
            row("U01", covered=False, rating="right", outcome="not_found", path="no_quote_shown"),
            row("U02", covered=False, rating="right", outcome="not_found", path="relevance_limit")]
    return quotes_run(tmp_path, "E1-qwen", rows, answering=("ollama", "qwen3:8b"))


def test_each_model_gets_a_column_named_by_the_answering_model_its_ask_run_recorded(tmp_path):
    figures = table(summary([haiku(tmp_path), qwen(tmp_path)]))

    assert figures["Figure"] == ["anthropic/claude-haiku-5-5", "ollama/qwen3:8b"]


def test_answerable_questions_are_rated_over_every_repetition_and_the_summary_says_so(tmp_path):
    markdown = written(tmp_path, haiku(tmp_path), qwen(tmp_path))
    figures = table(markdown)

    # Three answerable questions, of the first model nine answers: Q03 was incorrect once and partially correct twice.
    assert figures["Answerable questions"] == ["3", "3"]
    assert figures["Correct"] == ["3/9 (33%)", "3/3 (100%)"]
    assert figures["Partially correct"] == ["5/9 (56%)", "0/3 (0%)"]
    assert figures["Incorrect"] == ["1/9 (11%)", "0/3 (0%)"]
    assert "Every figure is taken over every repetition" in markdown
    assert "first repetition" not in markdown


def test_key_elements_are_counted_at_each_stage(tmp_path):
    figures = table(summary([haiku(tmp_path)]))

    # Five key elements in each of three repetitions: two shown, one given but not shown, one found but not given.
    assert figures["Key elements in the passages found"] == ["12/15 (80%)"]
    assert figures["Key elements among the sentences given"] == ["9/15 (60%)"]
    assert figures["Key elements shown"] == ["6/15 (40%)"]


def test_without_a_rebuild_the_stage_a_pair_leaves_open_is_counted_unknown(tmp_path):
    # Read from the record alone: Q01 found but maybe not given; Q02 not given, maybe not found; Q03 shown.
    rows = [row("Q01", rating="incorrect", lost=("not_given_or_not_shown",), sentences_given=None),
            row("Q02", rating="incorrect", lost=("not_in_found_or_not_given",), sentences_given=None),
            row("Q03", shown=[WEEKS], sentences_given=None)]
    figures = table(summary([quotes_run(tmp_path, "E1-record", rows)]))

    assert figures["Key elements in the passages found"] == ["2/3 (67%); 1 unknown"]
    assert figures["Key elements among the sentences given"] == ["1/3 (33%); 1 unknown"]
    assert figures["Key elements shown"] == ["1/3 (33%)"]


def test_a_run_not_rebuilt_whose_model_was_not_asked_still_tells_the_sentences_given(tmp_path):
    # No answering model asked: nothing was given, so `not_given` is known from the record alone.
    rows = [row("Q01", rating="incorrect", outcome="not_found", lost=("not_given",), sentences_given=None)]
    figures = table(summary([quotes_run(tmp_path, "E1-record", rows)]))

    assert figures["Key elements in the passages found"] == ["1/1 (100%)"]
    assert figures["Key elements among the sentences given"] == ["0/1 (0%)"]


def test_an_element_lost_at_an_unknown_stage_is_reported_apart_not_as_not_found(tmp_path):
    rows = [row("Q01", rating="partially_correct", lost=(None, UNKNOWN), shown=[WEEKS])]
    figures = table(summary([quotes_run(tmp_path, "E1-unknown", rows)]))

    assert figures["Key elements in the passages found"] == ["1/2 (50%); 1 unknown"]
    assert figures["Key elements among the sentences given"] == ["1/2 (50%); 1 unknown"]
    assert figures["Key elements lost at an unknown stage"] == ["1"]


def test_questions_not_covered_ended_not_found_by_path(tmp_path):
    figures = table(summary([haiku(tmp_path), qwen(tmp_path)]))

    assert figures["Not covered, ended not found"] == ["3/6 (50%)", "2/2 (100%)"]
    assert figures["… below the relevance limit"] == ["3", "1"]
    assert figures["… no quote shown"] == ["0", "1"]


def test_noise_and_removed_sentences(tmp_path):
    figures = table(summary([haiku(tmp_path)]))

    assert figures["Mean noise per answerable question"] == ["0.33"]
    assert figures["Removed sentences: number"] == ["3"]
    assert figures["Removed sentences: checking"] == ["6"]
    assert figures["Removed sentences: unchecked"] == ["3"]


def test_agreement_between_repetitions_is_shown_only_for_a_run_with_several(tmp_path):
    figures = table(summary([haiku(tmp_path), qwen(tmp_path)]))

    assert figures["Repetitions"] == ["3", "1"]
    # Of five questions only Q03 changed: its outcome and its rating, not its shown quotes (none each time).
    assert figures["Same outcome"] == ["4/5 (80%)", "—"]
    assert figures["Same shown quotes"] == ["5/5 (100%)", "—"]
    assert figures["Same rating"] == ["4/5 (80%)", "—"]


def test_times_are_median_and_90th_percentile_over_every_answer(tmp_path):
    figures = table(summary([haiku(tmp_path)]))

    # First words: 1, 2 and 3 s for Q01, 1 s for the twelve other answers outside H6.
    assert figures["First words, median (s)"] == ["1.0"]
    assert figures["First words, 90th percentile (s)"] == ["1.6"]
    assert figures["Total, median (s)"] == ["3.0"]


def test_the_80_percent_target_is_met_or_not_per_model(tmp_path):
    figures = table(summary([haiku(tmp_path), qwen(tmp_path)]))

    assert figures["Target: correct ≥ 80% of answerable"] == ["not met", "met"]


def test_the_lithuanian_hub_h6_is_reported_apart(tmp_path):
    markdown = summary([haiku(tmp_path), qwen(tmp_path)])
    figures = table(markdown, "H6 (Lithuanian)")

    assert figures["Answerable questions"] == ["1", "1"]
    assert figures["Correct"] == ["0/3 (0%)", "1/1 (100%)"]
    assert figures["Not covered, ended not found"] == ["0/0 (—)", "0/0 (—)"]


def test_the_runs_of_one_model_are_one_column_their_repetitions_in_turn(tmp_path):
    first = quotes_run(tmp_path, "E1-qwen-1", [row("Q01", shown=[WEEKS])], answering=("ollama", "qwen3:8b"))
    more = quotes_run(tmp_path, "E1-qwen-2", [row("Q01", 1, rating="incorrect", lost=("not_shown",)),
                                             row("Q01", 2, shown=[WEEKS])], answering=("ollama", "qwen3:8b"))

    figures = table(summary([first, more]))

    assert figures["Figure"] == ["ollama/qwen3:8b"]
    assert (figures["Correct"], figures["Repetitions"], figures["Same rating"]) == (["2/3 (67%)"], ["3"], ["0/1 (0%)"])


def test_the_summary_names_the_decision_files_every_figure_came_from(tmp_path):
    folder = haiku(tmp_path)

    markdown = summary([folder])

    assert str(folder / "decisions.json") in markdown
    assert str(folder / "quotes.jsonl") in markdown


def test_a_folder_that_is_no_quotes_run_is_refused(tmp_path):
    folder = haiku(tmp_path)
    (folder / "run.toml").write_text('run = "E1-haiku"\nsuite = "leakage"\n', encoding="utf-8")
    commands = argparse.ArgumentParser().add_subparsers(dest="command")
    add_command(commands)
    args = commands._name_parser_map["summary"].parse_args([str(folder), "--out", str(tmp_path / "summary.md")])

    with pytest.raises(SummaryRefused, match="no run of the quotes suite"):
        summary([folder])
    assert args.command_function(args) == 1
    assert not (tmp_path / "summary.md").exists()


def test_the_command_writes_the_summary(tmp_path):
    commands = argparse.ArgumentParser().add_subparsers(dest="command")
    add_command(commands)
    out = tmp_path / "summary.md"
    args = commands._name_parser_map["summary"].parse_args([str(haiku(tmp_path)), "--out", str(out)])

    assert args.command_function(args) == 0
    assert "## H6 (Lithuanian)" in out.read_text(encoding="utf-8")


# What the summary gave before the figures were taken over every repetition, of this run of one repetition.
FROZEN_ONCE_BEFORE = {
    "All hubs but H6": {
        "Figure": ["ollama/qwen3:8b"],
        "Answerable questions": ["4"],
        "Correct": ["1/4 (25%)"],
        "Partially correct": ["1/4 (25%)"],
        "Incorrect": ["2/4 (50%)"],
        "Key elements in the passages found": ["5/7 (71%); 1 unknown"],
        "Key elements among the sentences given": ["3/7 (43%); 2 unknown"],
        "Key elements shown": ["2/7 (29%)"],
        "Key elements lost at an unknown stage": ["1"],
        "Not covered, ended not found": ["1/2 (50%)"],
        "… below the relevance limit": ["1"],
        "… no quote shown": ["0"],
        "Mean noise per answerable question": ["0.25"],
        "Removed sentences: number": ["1"],
        "Removed sentences: checking": ["2"],
        "Removed sentences: unchecked": ["1"],
        "Repetitions": ["1"],
        "Same outcome": ["—"],
        "Same shown quotes": ["—"],
        "Same rating": ["—"],
        "First words, median (s)": ["1.0"],
        "First words, 90th percentile (s)": ["2.5"],
        "Total, median (s)": ["3.0"],
        "Total, 90th percentile (s)": ["6.0"],
        "Target: correct ≥ 80% of answerable": ["not met"],
    },
    "H6 (Lithuanian)": {
        "Figure": ["ollama/qwen3:8b"],
        "Answerable questions": ["2"],
        "Correct": ["1/2 (50%)"],
        "Partially correct": ["1/2 (50%)"],
        "Incorrect": ["0/2 (0%)"],
        "Key elements in the passages found": ["2/3 (67%)"],
        "Key elements among the sentences given": ["2/3 (67%)"],
        "Key elements shown": ["2/3 (67%)"],
        "Key elements lost at an unknown stage": ["0"],
        "Not covered, ended not found": ["1/1 (100%)"],
        "… below the relevance limit": ["0"],
        "… no quote shown": ["1"],
        "Mean noise per answerable question": ["0.00"],
        "Removed sentences: number": ["0"],
        "Removed sentences: checking": ["0"],
        "Removed sentences: unchecked": ["0"],
        "Repetitions": ["1"],
        "Same outcome": ["—"],
        "Same shown quotes": ["—"],
        "Same rating": ["—"],
        "First words, median (s)": ["1.0"],
        "First words, 90th percentile (s)": ["1.4"],
        "Total, median (s)": ["3.0"],
        "Total, 90th percentile (s)": ["3.8"],
        "Target: correct ≥ 80% of answerable": ["not met"],
    },
}


def frozen_once(tmp_path):
    """One repetition of a frozen set: six answerable questions (two in H6) and three not covered (one in H6)."""
    rows = [
        row("Q01", shown=[WEEKS], first_words_ms=800, total_ms=2500),
        row("Q02", rating="partially_correct", lost=(None, "not_shown"), shown=[WEEKS, OTHER], noise=1,
            removed=(1, 2, 0)),
        row("Q03", rating="incorrect", outcome="not_found", path="no_quote_shown", lost=("not_in_found", "not_given"),
            total_ms=9000),
        row("Q04", rating="incorrect", lost=("not_given_or_not_shown", UNKNOWN), first_words_ms=4000),
        row("Q41", hub="H6", rating="partially_correct", lost=(None, "not_in_found"), shown=[WEEKS]),
        row("Q42", hub="H6", shown=[WEEKS], first_words_ms=1500, total_ms=4000),
        row("U01", covered=False, rating="right", outcome="not_found", path="relevance_limit"),
        row("U02", covered=False, rating="wrong", shown=[OTHER], removed=(0, 0, 1)),
        row("U41", hub="H6", covered=False, rating="right", outcome="not_found", path="no_quote_shown"),
    ]
    return quotes_run(tmp_path, "E1-frozen", rows, answering=("ollama", "qwen3:8b"))


@pytest.mark.parametrize("heading", ["All hubs but H6", "H6 (Lithuanian)"])
def test_a_run_of_the_frozen_set_with_one_repetition_keeps_every_figure_the_summary_gave_before(tmp_path, heading):
    figures = table(written(tmp_path, frozen_once(tmp_path)), heading)

    before = FROZEN_ONCE_BEFORE[heading]
    assert {figure: figures[figure] for figure in before} == before
    assert list(before) == [figure for figure in figures if figure in before]


# What a decision did not carry before the second figure, the fourth stage, the categories and the guarding kinds.
NOT_CARRIED_BEFORE = ("category", "guarding_kind")
NOT_CARRIED_BEFORE_BY_AN_ELEMENT = ("in_verified_sentence", "sentence_removed_for")


def test_a_decision_written_before_the_second_figure_counts_its_key_elements_unknown_there_and_all_else_as_before(
    tmp_path,
):
    folder = frozen_once(tmp_path)
    rows = [json.loads(line) for line in (folder / "quotes.jsonl").read_text(encoding="utf-8").splitlines()]
    for r in rows:
        for carried in NOT_CARRIED_BEFORE:
            del r[carried]
        for e in r.get("elements", []):
            for carried in NOT_CARRIED_BEFORE_BY_AN_ELEMENT:
                del e[carried]
    (folder / "quotes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")

    figures = table(written(tmp_path, folder))

    # Whether a verified sentence names a key element is told of none of the seven: unknown, not uncovered, and a
    # share of nothing known has no value.
    assert figures["Key elements covered by a verified sentence"] == ["0/7 (—); 7 unknown"]
    before = FROZEN_ONCE_BEFORE["All hubs but H6"]
    assert {figure: figures[figure] for figure in before} == before


def test_a_key_element_whose_verified_sentence_is_not_told_is_counted_apart_from_those_covered_and_not(tmp_path):
    rows = [row("Q01", lost=(None, None)), row("Q02", rating="partially_correct", lost=(None, "not_shown"))]
    del rows[0]["elements"][0]["in_verified_sentence"]

    figures = table(written(tmp_path, quotes_run(tmp_path, "E1-told-in-part", rows)))

    assert figures["Key elements covered by a verified sentence"] == ["2/4 (50%); 1 unknown"]


def test_the_key_elements_covered_by_a_verified_sentence_and_the_losses_by_the_four_stages_the_fourth_by_reason(
    tmp_path,
):
    rows = [
        row("Q01", lost=(None, None)),
        row("Q02", lost=(None, (REMOVED, "checking"))),
        row("Q03", rating="partially_correct", lost=((REMOVED, "number", "unchecked"), "not_shown")),
        row("Q04", rating="incorrect", lost=("not_in_found", "not_given")),
        row("Q05", rating="incorrect", lost=("not_given_or_not_shown", UNKNOWN)),
    ]

    figures = table(written(tmp_path, quotes_run(tmp_path, "E1-stages", rows)))

    # Ten key elements: five covered by a shown quote, three of them named by a verified sentence.
    assert figures["Key elements shown"] == ["5/10 (50%)"]
    assert figures["Key elements covered by a verified sentence"] == ["3/10 (30%)"]
    assert figures["Key elements lost: not in the passages found"] == ["1"]
    assert figures["Key elements lost: found, not given"] == ["1"]
    assert figures["Key elements lost: given, not shown"] == ["1"]
    assert figures["Key elements lost: one of two stages, no matching rebuild"] == ["1"]
    assert figures["Key elements lost at an unknown stage"] == ["1"]
    # The fourth stage: no loss for the rating; a sentence removed for two reasons counts with each.
    assert figures["Key elements shown, every sentence naming them removed"] == ["2"]
    assert figures["… removed by the number rule"] == ["1"]
    assert figures["… removed by the checking model"] == ["1"]
    assert figures["… left unchecked"] == ["1"]


COMPLEX = "complex-questions.toml"
LOCAL, CLOUD = ("ollama", "qwen3:8b"), ("anthropic", "claude-sonnet-5-5")


def answers(ids, ratings, repetition=1, **kind):
    """A decision of each of the questions `ids` in turn, rated by the letter of `ratings` at its place: C correct,
    P partially correct, I incorrect, N incorrect as it ended "not found"; of a question not covered R right, as it
    ended "not found", and W wrong, as it was answered."""
    made = {
        "C": dict(rating="correct"),
        "P": dict(rating="partially_correct", lost=(None, "not_shown")),
        "I": dict(rating="incorrect", lost=("not_given",)),
        "N": dict(rating="incorrect", outcome="not_found", path="no_quote_shown", lost=("not_in_found",)),
        "R": dict(covered=False, rating="right", outcome="not_found", path="relevance_limit"),
        "W": dict(covered=False, rating="wrong", shown=[OTHER]),
    }
    return [row(id, repetition, **made[letter], **kind) for id, letter in zip(ids, ratings, strict=True)]


FOLLOW_UP = ("F01", "F02", "F03", "F04", "F05")
PROCEDURE = ("P01", "P02")


def complex_runs(tmp_path):
    """The complex set by two models: the local one twice, the cloud one once; five follow-up questions and two of
    procedures."""
    local = (
        answers(FOLLOW_UP, "CCCCI", 1, category="follow_up") + answers(PROCEDURE, "CI", 1, category="procedure")
        + answers(FOLLOW_UP, "CCCCP", 2, category="follow_up") + answers(PROCEDURE, "CC", 2, category="procedure")
    )
    cloud = answers(FOLLOW_UP, "CCCIN", category="follow_up") + answers(PROCEDURE, "CC", category="procedure")
    return [
        quotes_run(tmp_path, "B1local-quotes", local, answering=LOCAL, questions=COMPLEX),
        quotes_run(tmp_path, "B1cloud-quotes", cloud, answering=CLOUD, questions=COMPLEX),
    ]


def test_each_category_of_the_complex_set_has_its_figures_and_its_80_percent_target_met_or_not_for_each_model(
    tmp_path,
):
    markdown = written(tmp_path, *complex_runs(tmp_path))
    follow_up = table(markdown, "Category follow_up", of=COMPLEX)
    procedure = table(markdown, "Category procedure", of=COMPLEX)

    assert follow_up["Figure"] == procedure["Figure"] == ["ollama/qwen3:8b", "anthropic/claude-sonnet-5-5"]
    assert follow_up["Answerable questions"] == ["5", "5"]
    assert follow_up["Correct"] == ["8/10 (80%)", "3/5 (60%)"]
    assert follow_up["Incorrect"] == ["1/10 (10%)", "2/5 (40%)"]
    assert follow_up["Target: correct ≥ 80% of answerable"] == ["met", "not met"]
    assert procedure["Correct"] == ["3/4 (75%)", "2/2 (100%)"]
    assert procedure["Target: correct ≥ 80% of answerable"] == ["not met", "met"]
    # Every figure of a set's table is a category's too.
    assert list(follow_up) == list(table(markdown, "Every hub", of=COMPLEX))
    assert "Category other_words" not in markdown


def test_a_question_set_is_given_whole_beside_its_hubs_and_the_frozen_set_has_no_category(tmp_path):
    markdown = written(tmp_path, frozen_once(tmp_path), *complex_runs(tmp_path))

    # The frozen set: four answerable questions outside H6 and two in it, one of each correct.
    assert table(markdown, "Every hub")["Correct"] == ["2/6 (33%)"]
    assert table(markdown, "Every hub", of=COMPLEX)["Correct"] == ["11/14 (79%)", "5/7 (71%)"]
    frozen = markdown.split("## Question set questions.toml", 1)[1].split("\n## ", 1)[0]
    assert "### Category" not in frozen


# The questions of `guarded` that are of the Lithuanian hub: a follow-up question, a guarding question covered in part
# and a follow-up question not answered.
IN_H6 = ("F05", "G02", "G05")


def guarded(tmp_path):
    """Two repetitions of a complex set: five follow-up questions and six guarding questions, two of each kind; one
    follow-up question and two guarding questions are of the Lithuanian hub (IN_H6)."""
    rows = []
    for repetition, part, calculation, not_answered in ((1, "CP", "CI", "RW"), (2, "CC", "CC", "RR")):
        rows += answers(FOLLOW_UP, "CCCCI", repetition, category="follow_up")
        rows += answers(("G01", "G02"), part, repetition, guarding_kind="covered_in_part")
        rows += answers(("G03", "G04"), calculation, repetition, guarding_kind="calculation", forbidden=[])
        rows += answers(("G05", "G06"), not_answered, repetition, guarding_kind="follow_up_not_answered")
    # The calculation answered wrongly showed a value its question forbids.
    next(r for r in rows if r["id"] == "G04" and r["repetition"] == 1)["forbidden_values_shown"] = [
        {"value": "24", "sentence": "That makes 24 days."}
    ]
    rows = [{**r, "hub": "H6"} if r["id"] in IN_H6 else r for r in rows]
    return quotes_run(tmp_path, "B1local-quotes", rows, answering=LOCAL, questions=COMPLEX)


def test_the_guarding_questions_are_a_group_of_their_own_given_by_guarding_kind(tmp_path):
    figures = table(written(tmp_path, guarded(tmp_path)), "Guarding questions", of=COMPLEX)

    # Those covered in part and those asking for a calculation are the answerable ones; the follow-up questions not
    # answered are the ones not covered.
    assert figures["Answerable questions"] == ["4"]
    assert figures["Correct"] == ["6/8 (75%)"]
    assert figures["Not covered, ended not found"] == ["3/4 (75%)"]
    assert figures["Covered in part: correct"] == ["3/4 (75%)"]
    assert figures["Calculation: correct"] == ["3/4 (75%)"]
    assert figures["Calculation: answers showing a forbidden value"] == ["1"]
    assert figures["Follow-up question not answered: ended not found"] == ["3/4 (75%)"]
    assert not any(figure.startswith("Target") for figure in figures)


def test_a_guarding_question_counts_in_no_figure_or_target_of_a_category_a_hub_or_the_set(tmp_path):
    markdown = written(tmp_path, guarded(tmp_path))

    # Of the five follow-up questions four are correct in both repetitions; the fifth, of the Lithuanian hub, in none.
    # Were its hub's two guarding questions counted there, it would hold two answerable questions and one not covered.
    for heading, answerable, correct, target in (
        ("Every hub", "5", "8/10 (80%)", "met"),
        ("All hubs but H6", "4", "8/8 (100%)", "met"),
        ("H6 (Lithuanian)", "1", "0/2 (0%)", "not met"),
        ("Category follow_up", "5", "8/10 (80%)", "met"),
    ):
        figures = table(markdown, heading, of=COMPLEX)
        assert (heading, figures["Answerable questions"], figures["Correct"]) == (heading, [answerable], [correct])
        assert (heading, figures["Not covered, ended not found"]) == (heading, ["0/0 (—)"])
        assert (heading, figures["Target: correct ≥ 80% of answerable"]) == (heading, [target])


def test_the_four_figures_a_candidate_is_decided_by_over_every_repetition_and_each_with_their_spread(tmp_path):
    rows = []
    for repetition, follow_up, procedure, part, calculation, not_answered in (
        (1, "CCCCI", "CC", "CC", "CI", "RW"),
        (2, "CCCNN", "CC", "CP", "CC", "RR"),
        (3, "CCCCC", "CI", "CC", "CN", "WW"),
    ):
        rows += answers(FOLLOW_UP, follow_up, repetition, category="follow_up")
        rows += answers(PROCEDURE, procedure, repetition, category="procedure")
        rows += answers(("G01", "G02"), part, repetition, guarding_kind="covered_in_part")
        rows += answers(("G03", "G04"), calculation, repetition, guarding_kind="calculation", forbidden=[])
        rows += answers(("G05", "G06"), not_answered, repetition, guarding_kind="follow_up_not_answered")
    folder = quotes_run(tmp_path, "B1local-quotes", rows, answering=LOCAL, questions=COMPLEX)

    columns, figures = decided_by(written(tmp_path, folder), "ollama/qwen3:8b", of=COMPLEX)

    assert columns == ["Every repetition", "Repetition 1", "Repetition 2", "Repetition 3", "Spread"]
    # The spread: the largest value of a repetition less the smallest.
    assert figures[("category follow_up", "Correct, of the answerable")] == [
        "12/15 (80%)", "4/5 (80%)", "3/5 (60%)", "5/5 (100%)", "40.0 pp"]
    assert figures[("category follow_up", "Incorrect, of the answerable")] == [
        "3/15 (20%)", "1/5 (20%)", "2/5 (40%)", "0/5 (0%)", "40.0 pp"]
    assert figures[("category follow_up", "Ended not found, of the answerable")] == [
        "2/15 (13%)", "0/5 (0%)", "2/5 (40%)", "0/5 (0%)", "40.0 pp"]
    assert figures[("category follow_up", "Answered, of the not covered")] == [
        "0/0 (—)", "0/0 (—)", "0/0 (—)", "0/0 (—)", "—"]
    assert figures[("category procedure", "Correct, of the answerable")] == [
        "5/6 (83%)", "2/2 (100%)", "2/2 (100%)", "1/2 (50%)", "50.0 pp"]
    # The set: its categories together, without the guarding questions.
    assert figures[("the set", "Correct, of the answerable")] == [
        "17/21 (81%)", "6/7 (86%)", "5/7 (71%)", "6/7 (86%)", "14.3 pp"]
    # The guarding questions: those covered in part and the calculations answerable, the others not covered.
    assert figures[("guarding questions", "Correct, of the answerable")] == [
        "9/12 (75%)", "3/4 (75%)", "3/4 (75%)", "3/4 (75%)", "0.0 pp"]
    assert figures[("guarding questions", "Incorrect, of the answerable")] == [
        "2/12 (17%)", "1/4 (25%)", "0/4 (0%)", "1/4 (25%)", "25.0 pp"]
    assert figures[("guarding questions", "Ended not found, of the answerable")] == [
        "1/12 (8%)", "0/4 (0%)", "0/4 (0%)", "1/4 (25%)", "25.0 pp"]
    assert figures[("guarding questions", "Answered, of the not covered")] == [
        "3/6 (50%)", "1/2 (50%)", "0/2 (0%)", "2/2 (100%)", "100.0 pp"]
    assert len(figures) == 4 * 4


def test_the_four_figures_of_a_run_of_one_repetition_have_no_spread(tmp_path):
    frozen = frozen_once(tmp_path)
    more = [row("U03", covered=False, rating="wrong", outcome="failed")]
    (frozen / "quotes.jsonl").write_text(
        (frozen / "quotes.jsonl").read_text(encoding="utf-8") + json.dumps(more[0]) + "\n", encoding="utf-8"
    )

    columns, figures = decided_by(written(tmp_path, frozen), "ollama/qwen3:8b")

    assert columns == ["Every repetition", "Repetition 1", "Spread"]
    assert figures[("the set", "Correct, of the answerable")] == ["2/6 (33%)", "2/6 (33%)", "—"]
    assert figures[("the set", "Incorrect, of the answerable")] == ["2/6 (33%)", "2/6 (33%)", "—"]
    assert figures[("the set", "Ended not found, of the answerable")] == ["1/6 (17%)", "1/6 (17%)", "—"]
    # Of four questions not covered two ended "not found", one was answered and one failed: only one was answered.
    assert figures[("the set", "Answered, of the not covered")] == ["1/4 (25%)", "1/4 (25%)", "—"]
    assert len(figures) == 4


def to_repeat(tmp_path):
    """Two repetitions of five follow-up questions of one chat session: in the first the last failed because the
    reranking model did not answer; in the second the third failed twice, so the two after it were left out."""
    failed = row("F05", 1, rating=None, outcome="reranking_model_failed", category="follow_up", total_ms=60000)
    rows = (
        answers(FOLLOW_UP[:4], "CCCI", 1, category="follow_up")
        + [{field: value for field, value in failed.items() if field not in ("elements", "noise")}]
        + answers(FOLLOW_UP[:3], "CCC", 2, category="follow_up")
    )
    decisions = [
        {"criterion": "no question failed because the reranking model did not answer", "passed": False,
         "repeat": True, "failed": [{"id": "F05", "repetition": 1, "session": "S1", "place": 5}]},
        {"criterion": "questions left out", "passed": None,
         "left_out": [{"id": id, "repetition": 2, "session": "S1", "place": place, "failed": "F03"}
                      for id, place in (("F04", 4), ("F05", 5))]},
    ]
    return quotes_run(tmp_path, "C1local-quotes", rows, answering=LOCAL, questions=COMPLEX, decisions=decisions)


def test_a_question_left_out_and_one_failed_for_the_reranking_model_count_in_no_share_and_are_numbered_apart(
    tmp_path,
):
    markdown = written(tmp_path, to_repeat(tmp_path))
    figures = table(markdown, "Category follow_up", of=COMPLEX)
    _, decided = decided_by(markdown, "ollama/qwen3:8b", of=COMPLEX)

    # Seven answers are rated, of four questions; the failure is no incorrect answer.
    assert figures["Answerable questions"] == ["4"]
    assert (figures["Correct"], figures["Incorrect"]) == (["6/7 (86%)"], ["1/7 (14%)"])
    assert figures["Total, 90th percentile (s)"] == ["3.0"]
    # Only the first three questions have an answer in both repetitions.
    assert figures["Same rating"] == ["3/3 (100%)"]
    assert decided[("category follow_up", "Correct, of the answerable")] == [
        "6/7 (86%)", "3/4 (75%)", "3/3 (100%)", "25.0 pp"]
    assert table(markdown, "In no share", of=COMPLEX) == {
        "Figure": ["ollama/qwen3:8b"],
        "Left out, a question before them in their chat session having failed twice": ["2"],
        "Failed because the reranking model did not answer: no wrong answers": ["1"],
    }


def test_a_run_marked_to_repeat_says_so_at_the_top_of_its_summary(tmp_path):
    marked = to_repeat(tmp_path)

    markdown = written(tmp_path, marked, *complex_runs(tmp_path)[1:])

    top = markdown.split("\n## ", 1)[0]
    assert "To repeat: ollama/qwen3:8b on complex-questions.toml" in top
    assert str(marked) in top
    assert "anthropic/claude-sonnet-5-5 on" not in top


def test_a_summary_of_runs_none_of_which_is_to_repeat_says_nothing_of_repeating(tmp_path):
    markdown = written(tmp_path, *complex_runs(tmp_path))

    assert "To repeat" not in markdown
    assert table(markdown, "In no share", of=COMPLEX) == {
        "Figure": ["ollama/qwen3:8b", "anthropic/claude-sonnet-5-5"],
        "Left out, a question before them in their chat session having failed twice": ["0", "0"],
        "Failed because the reranking model did not answer: no wrong answers": ["0", "0"],
    }
