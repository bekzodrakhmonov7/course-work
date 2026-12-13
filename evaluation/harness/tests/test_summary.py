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


def row(id, repetition=1, *, hub="H1", covered=True, rating="correct", outcome="answered", path=None, shown=(),
        lost=(None,), noise=0, removed=(0, 0, 0), first_words_ms=1000, total_ms=3000, sentences_given="rebuilt"):
    line = {
        "id": id, "repetition": repetition, "hub": hub, "covered": covered, "outcome": outcome,
        "not_found_path": path, "rating": rating,
        "shown": [{"number": n, "text": t} for n, t in enumerate(shown, start=1)],
        "removed": dict(zip(("number", "checking", "unchecked"), removed)),
        "search_ms": 100, "first_words_ms": first_words_ms, "total_ms": total_ms, "from_memory": False,
        "sentences_given": sentences_given,
    }
    if covered:
        line["elements"] = [
            {
                "element": i,
                "covered_by": None if stage else {"number": 1, "text": WEEKS},
                "lost_in": None if stage == UNKNOWN else stage,
            }
            for i, stage in enumerate(lost)
        ]
        line["noise"] = noise
    return line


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
    part = markdown.split(f"\n## Question set {of}\n", 1)[1].split("\n## ", 1)[0]
    section = part.split(f"\n### {heading}\n", 1)[1].split("\n#", 1)[0]
    lines = [line for line in section.splitlines() if line.startswith("|")]
    cells = [[cell.strip() for cell in line.strip("|").split("|")] for line in lines]
    return {cells[0][0]: cells[0][1:], **{c[0]: c[1:] for c in cells[2:]}}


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
