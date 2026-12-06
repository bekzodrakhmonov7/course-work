"""The summary on the decision files of fake quotes runs: one markdown table comparing the models, H6 apart."""

import argparse
import json

from evaluation.harness.summary import add_command, summary

WEEKS = "Production access is given only after 6 weeks in the team."
OTHER = "The VPN client is installed by IT."


def row(id, repetition=1, *, hub="H1", covered=True, rating="correct", outcome="answered", path=None, shown=(),
        lost=(None,), noise=0, removed=(0, 0, 0), first_words_ms=1000, total_ms=3000):
    line = {
        "id": id, "repetition": repetition, "hub": hub, "covered": covered, "outcome": outcome,
        "not_found_path": path, "rating": rating,
        "shown": [{"number": n, "text": t} for n, t in enumerate(shown, start=1)],
        "removed": dict(zip(("number", "checking", "unchecked"), removed)),
        "search_ms": 100, "first_words_ms": first_words_ms, "total_ms": total_ms, "from_memory": False,
    }
    if covered:
        line["elements"] = [
            {"element": i, "covered_by": None if stage else {"number": 1, "text": WEEKS}, "lost_in": stage}
            for i, stage in enumerate(lost)
        ]
        line["noise"] = noise
    return line


def quotes_run(tmp_path, name, rows, *, answering=("anthropic", "claude-haiku-5-5"), model="anthropic/x"):
    """A quotes run folder (run.toml naming its ask run, decisions.json, quotes.jsonl) and the ask run it read, whose
    run.toml records each hub's answering model."""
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
        f'run = "{name}"\nsuite = "quotes"\nasked = {json.dumps(str(asked))}\nmodel = "{model}"\n', encoding="utf-8"
    )
    (folder / "decisions.json").write_text("[]", encoding="utf-8")
    (folder / "quotes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return folder


def table(markdown, heading="## All hubs but H6"):
    """The figures of the table under `heading`: {figure: [one cell per model]}."""
    section = markdown.split(heading, 1)[1].split("\n## ", 1)[0]
    lines = [line for line in section.splitlines() if line.startswith("|")]
    cells = [[cell.strip() for cell in line.strip("|").split("|")] for line in lines]
    return {cells[0][0]: cells[0][1:], **{c[0]: c[1:] for c in cells[2:]}}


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


def test_answerable_questions_are_rated_on_the_first_repetition(tmp_path):
    figures = table(summary([haiku(tmp_path), qwen(tmp_path)]))

    assert figures["Answerable questions"] == ["3", "3"]
    assert figures["Correct"] == ["1/3 (33%)", "3/3 (100%)"]
    assert figures["Partially correct"] == ["1/3 (33%)", "0/3 (0%)"]
    assert figures["Incorrect"] == ["1/3 (33%)", "0/3 (0%)"]


def test_key_elements_are_counted_at_each_stage(tmp_path):
    figures = table(summary([haiku(tmp_path)]))

    # Five key elements in the first repetition: two shown, one given but not shown, one found but not given.
    assert figures["Key elements in the passages found"] == ["4/5 (80%)"]
    assert figures["Key elements among the sentences given"] == ["3/5 (60%)"]
    assert figures["Key elements shown"] == ["2/5 (40%)"]


def test_without_a_rebuild_the_sentences_given_are_unknown(tmp_path):
    figures = table(summary([qwen(tmp_path)]))

    assert figures["Key elements among the sentences given"] == ["—"]


def test_questions_not_covered_ended_not_found_by_path(tmp_path):
    figures = table(summary([haiku(tmp_path), qwen(tmp_path)]))

    assert figures["Not covered, ended not found"] == ["1/2 (50%)", "2/2 (100%)"]
    assert figures["… below the relevance limit"] == ["1", "1"]
    assert figures["… no quote shown"] == ["0", "1"]


def test_noise_and_removed_sentences(tmp_path):
    figures = table(summary([haiku(tmp_path)]))

    assert figures["Mean noise per answerable question"] == ["0.33"]
    assert figures["Removed sentences: number"] == ["1"]
    assert figures["Removed sentences: checking"] == ["2"]
    assert figures["Removed sentences: unchecked"] == ["1"]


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
    figures = table(markdown, "## H6 (Lithuanian)")

    assert figures["Answerable questions"] == ["1", "1"]
    assert figures["Correct"] == ["0/1 (0%)", "1/1 (100%)"]
    assert figures["Not covered, ended not found"] == ["0/0 (—)", "0/0 (—)"]


def test_the_runs_of_one_model_are_one_column_their_repetitions_in_turn(tmp_path):
    first = quotes_run(tmp_path, "E1-qwen-1", [row("Q01", shown=[WEEKS])], answering=("ollama", "qwen3:8b"))
    more = quotes_run(tmp_path, "E1-qwen-2", [row("Q01", 1, rating="incorrect", lost=("not_shown",)),
                                             row("Q01", 2, shown=[WEEKS])], answering=("ollama", "qwen3:8b"))

    figures = table(summary([first, more]))

    assert figures["Figure"] == ["ollama/qwen3:8b"]
    assert (figures["Correct"], figures["Repetitions"], figures["Same rating"]) == (["1/1 (100%)"], ["3"], ["0/1 (0%)"])


def test_the_summary_names_the_decision_files_every_figure_came_from(tmp_path):
    folder = haiku(tmp_path)

    markdown = summary([folder])

    assert str(folder / "decisions.json") in markdown
    assert str(folder / "quotes.jsonl") in markdown


def test_the_command_writes_the_summary(tmp_path):
    commands = argparse.ArgumentParser().add_subparsers(dest="command")
    add_command(commands)
    out = tmp_path / "summary.md"
    args = commands._name_parser_map["summary"].parse_args([str(haiku(tmp_path)), "--out", str(out)])

    assert args.command_function(args) == 0
    assert "## H6 (Lithuanian)" in out.read_text(encoding="utf-8")
