"""The comparison of a candidate's run with the accepted state's, on the decision files of fake quotes runs and through
the harness's entry point: each condition of "kept" printed as met or not, a difference held against the baseline's
spread between repetitions."""

import json

from evaluation.harness.__main__ import main

FROZEN, COMPLEX = "questions.toml", "complex-questions.toml"

# What a letter says of a decision: C correct, P partially correct, I incorrect, N incorrect as it ended "not found";
# of a question not covered R right, as it ended "not found", W wrong, as it was answered.
LETTERS = {
    "C": {"covered": True, "rating": "correct", "outcome": "answered"},
    "P": {"covered": True, "rating": "partially_correct", "outcome": "answered"},
    "I": {"covered": True, "rating": "incorrect", "outcome": "answered"},
    "N": {"covered": True, "rating": "incorrect", "outcome": "not_found"},
    "R": {"covered": False, "rating": "right", "outcome": "not_found"},
    "W": {"covered": False, "rating": "wrong", "outcome": "answered"},
}


def decisions_of(prefix, repetitions, *, first_words_ms=1000, total_ms=3000, **kind):
    """The decisions of the questions named by `prefix`: `repetitions` gives a string to each repetition, whose letter
    at a place says how the question at that place was decided. Only what the figures are taken of is in them."""
    return [
        {
            "id": f"{prefix}{place:02}", "repetition": repetition, "hub": "H1", "category": None, "guarding_kind": None,
            **LETTERS[letter], **kind, "first_words_ms": first_words_ms, "total_ms": total_ms,
        }
        for repetition, letters in enumerate(repetitions, start=1)
        for place, letter in enumerate(letters, start=1)
    ]


def quotes_run(tmp_path, name, questions, rows, *, model="qwen3:8b", decisions=()):
    """A quotes run folder (run.toml naming its ask run and its question file, decisions.json, quotes.jsonl) and the
    ask run it read, whose run.toml records the answering model."""
    asked = tmp_path / f"{name}-asked"
    asked.mkdir()
    (asked / "run.toml").write_text(
        f'run = "{name}"\n\n[answering_models."H1"]\nprovider = "ollama"\nname = "{model}"\n', encoding="utf-8"
    )
    folder = tmp_path / name
    folder.mkdir()
    (folder / "run.toml").write_text(
        f'run = "{name}"\nsuite = "quotes"\nasked = {json.dumps(str(asked))}\n'
        f"questions = {json.dumps(str(tmp_path / questions))}\n",
        encoding="utf-8",
    )
    (folder / "decisions.json").write_text(json.dumps(list(decisions)), encoding="utf-8")
    (folder / "quotes.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return folder


# The baseline, three repetitions. Its spreads between repetitions, in percentage points: the frozen set 10 for the
# correct share (8, 7 and 8 of 10), 10 for the incorrect, 10 for "not found" and 20 for the questions not covered
# that were answered (1, 0 and 1 of 5); follow-up 10 (5, 6 and 5 of 10) and procedure 0; the guarding questions 25
# for the correct share (3, 3 and 4 of 4), 25 for the incorrect, 0 for "not found" and 50 for the follow-up
# questions not answered that were answered (0, 1 and 0 of 2).
BASELINE = {
    "frozen": ["CCCCCCCCII", "CCCCCCCIIN", "CCCCCCCCIN"],
    "frozen_not_covered": ["RRRRW", "RRRRR", "RRRRW"],
    "follow_up": ["CCCCCIIIII", "CCCCCCIIII", "CCCCCIIIII"],
    "procedure": ["CCCCCCCIII", "CCCCCCCIII", "CCCCCCCIII"],
    "covered_in_part": ["CC", "CP", "CC"],
    "calculation": ["CI", "CC", "CC"],
    "follow_up_not_answered": ["RR", "RW", "RR"],
}


def run(tmp_path, name, *, times=(1000, 3000), model="qwen3:8b", decisions=(), **changed):
    """The quotes runs of one run on both sets, the frozen set's and the complex set's: decided as the baseline,
    but for what `changed` gives anew."""
    said = {**BASELINE, **changed}
    ms = {"first_words_ms": times[0], "total_ms": times[1]}
    frozen = decisions_of("Q", said["frozen"], **ms) + decisions_of("U", said["frozen_not_covered"], **ms)
    complex_set = (
        decisions_of("F", said["follow_up"], category="follow_up", **ms)
        + decisions_of("P", said["procedure"], category="procedure", **ms)
        + decisions_of("GP", said["covered_in_part"], guarding_kind="covered_in_part", **ms)
        + decisions_of("GC", said["calculation"], guarding_kind="calculation", **ms)
        + decisions_of("GF", said["follow_up_not_answered"], guarding_kind="follow_up_not_answered", **ms)
    )
    return [
        quotes_run(tmp_path, f"{name}frozen-quotes", FROZEN, frozen, model=model),
        quotes_run(tmp_path, f"{name}complex-quotes", COMPLEX, complex_set, model=model, decisions=decisions),
    ]


def arguments(candidate, accepted, baseline, categories=("follow_up",)):
    return [
        "compare",
        "--candidate", *map(str, candidate),
        "--accepted", *map(str, accepted),
        "--baseline", *map(str, baseline),
        "--categories", *categories,
    ]  # fmt: skip


def compared(capsys, candidate, accepted, baseline, categories=("follow_up",)):
    """What the `compare` command prints of the three runs."""
    assert main(arguments(candidate, accepted, baseline, categories)) == 0
    return capsys.readouterr().out


def cells_under(markdown, heading):
    section = markdown.split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0]
    lines = [line for line in section.splitlines() if line.startswith("|")]
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in lines][2:]


def conditions(markdown):
    """Each condition of "kept" with how it is printed."""
    return {condition: met for condition, met in cells_under(markdown, 'The conditions of "kept"')}


def figures(markdown):
    """By what it is of and the figure: the accepted state's value, the candidate's, the difference, the baseline's
    spread it was held against, and what the difference reads as."""
    return {(of, figure): rest for of, figure, *rest in cells_under(markdown, "The figures the conditions are of")}


FROZEN_AND_GUARDING = [
    f"{of}: {condition}"
    for of in ("Frozen set", "Guarding questions")
    for condition in (
        "the correct share does not fall",
        "the incorrect share of answerable questions does not rise",
        'answerable questions do not end "not found" more often',
        "questions not covered are not answered more often",
    )
]
RISES = "The correct share rises in at least one of the candidate's categories"
FALLS_NOWHERE = "The correct share falls in no category of the complex set"


def test_a_candidate_whose_category_rises_by_more_than_the_baselines_spread_meets_every_condition(tmp_path, capsys):
    baseline = run(tmp_path, "B1")
    candidate = run(tmp_path, "C1", follow_up=["CCCCCCCCII", "CCCCCCCCII", "CCCCCCCCII"])

    markdown = compared(capsys, candidate, accepted=baseline, baseline=baseline)

    assert conditions(markdown) == dict.fromkeys([RISES, FALLS_NOWHERE, *FROZEN_AND_GUARDING], "met")
    # Each line: the two values, the difference and the spread it was held against.
    lines = figures(markdown)
    assert lines[("category follow_up", "Correct, of the answerable")] == [
        "16/30 (53%)", "24/30 (80%)", "+26.7 pp", "10.0 pp", "rise"]
    assert lines[("category procedure", "Correct, of the answerable")] == [
        "21/30 (70%)", "21/30 (70%)", "+0.0 pp", "0.0 pp", "no change"]
    assert lines[("frozen set", "Correct, of the answerable")] == [
        "23/30 (77%)", "23/30 (77%)", "+0.0 pp", "10.0 pp", "no change"]
    assert lines[("frozen set", "Answered, of the not covered")] == [
        "2/15 (13%)", "2/15 (13%)", "+0.0 pp", "20.0 pp", "no change"]
    assert lines[("guarding questions", "Correct, of the answerable")] == [
        "10/12 (83%)", "10/12 (83%)", "+0.0 pp", "25.0 pp", "no change"]
    assert lines[("guarding questions", "Answered, of the not covered")] == [
        "1/6 (17%)", "1/6 (17%)", "+0.0 pp", "50.0 pp", "no change"]
    # The correct share of each category, and the four figures of the frozen set and of the guarding questions.
    assert len(lines) == 2 + 4 + 4


def test_a_difference_no_larger_than_the_baselines_spread_is_no_change_for_a_gain_as_for_a_loss(tmp_path, capsys):
    baseline = run(tmp_path, "B1")
    # Follow-up gains three answers of thirty and the frozen set loses three: ten points each, the spread itself.
    candidate = run(
        tmp_path,
        "C1",
        follow_up=["CCCCCCIIII", "CCCCCCCIII", "CCCCCCIIII"],
        frozen=["CCCCCCCIII", "CCCCCCIIIN", "CCCCCCCIIN"],
    )

    markdown = compared(capsys, candidate, accepted=baseline, baseline=baseline)

    lines = figures(markdown)
    assert lines[("category follow_up", "Correct, of the answerable")] == [
        "16/30 (53%)", "19/30 (63%)", "+10.0 pp", "10.0 pp", "no change"]
    assert lines[("frozen set", "Correct, of the answerable")] == [
        "23/30 (77%)", "20/30 (67%)", "-10.0 pp", "10.0 pp", "no change"]
    assert lines[("frozen set", "Incorrect, of the answerable")] == [
        "7/30 (23%)", "10/30 (33%)", "+10.0 pp", "10.0 pp", "no change"]
    # No category of the candidate rose, so it is not kept; nothing fell or rose elsewhere either.
    assert conditions(markdown) == {RISES: "not met", **dict.fromkeys([FALLS_NOWHERE, *FROZEN_AND_GUARDING], "met")}


def test_a_difference_larger_than_the_baselines_spread_is_a_fall_or_a_rise_and_fails_its_condition(tmp_path, capsys):
    baseline = run(tmp_path, "B1")
    candidate = run(
        tmp_path,
        "C1",
        follow_up=["CCCCCCCCII", "CCCCCCCCII", "CCCCCCCCII"],
        procedure=["CCCCCCCIII", "CCCCCCCIII", "CCCCCCIIII"],
        frozen=["CCCCCCIIIN", "CCCCCCIIIN", "CCCCCCCINN"],
        frozen_not_covered=["RRRWW", "RRRWW", "RRRWW"],
        covered_in_part=["CI", "CI", "CN"],
        calculation=["CI", "CI", "CI"],
        follow_up_not_answered=["WW", "RW", "WW"],
    )

    markdown = compared(capsys, candidate, accepted=baseline, baseline=baseline)

    lines = figures(markdown)
    # Procedure had no spread at the baseline: one answer fewer is a fall.
    assert lines[("category procedure", "Correct, of the answerable")] == [
        "21/30 (70%)", "20/30 (67%)", "-3.3 pp", "0.0 pp", "fall"]
    assert lines[("frozen set", "Correct, of the answerable")] == [
        "23/30 (77%)", "19/30 (63%)", "-13.3 pp", "10.0 pp", "fall"]
    assert lines[("frozen set", "Incorrect, of the answerable")] == [
        "7/30 (23%)", "11/30 (37%)", "+13.3 pp", "10.0 pp", "rise"]
    assert lines[("frozen set", "Ended not found, of the answerable")] == [
        "2/30 (7%)", "4/30 (13%)", "+6.7 pp", "10.0 pp", "no change"]
    assert lines[("frozen set", "Answered, of the not covered")] == [
        "2/15 (13%)", "6/15 (40%)", "+26.7 pp", "20.0 pp", "rise"]
    assert lines[("guarding questions", "Correct, of the answerable")] == [
        "10/12 (83%)", "6/12 (50%)", "-33.3 pp", "25.0 pp", "fall"]
    assert lines[("guarding questions", "Incorrect, of the answerable")] == [
        "1/12 (8%)", "6/12 (50%)", "+41.7 pp", "25.0 pp", "rise"]
    assert lines[("guarding questions", "Ended not found, of the answerable")] == [
        "0/12 (0%)", "1/12 (8%)", "+8.3 pp", "0.0 pp", "rise"]
    assert lines[("guarding questions", "Answered, of the not covered")] == [
        "1/6 (17%)", "5/6 (83%)", "+66.7 pp", "50.0 pp", "rise"]
    assert conditions(markdown) == {
        RISES: "met",
        FALLS_NOWHERE: "not met",
        "Frozen set: the correct share does not fall": "not met",
        "Frozen set: the incorrect share of answerable questions does not rise": "not met",
        'Frozen set: answerable questions do not end "not found" more often': "met",
        "Frozen set: questions not covered are not answered more often": "not met",
        "Guarding questions: the correct share does not fall": "not met",
        "Guarding questions: the incorrect share of answerable questions does not rise": "not met",
        'Guarding questions: answerable questions do not end "not found" more often': "not met",
        "Guarding questions: questions not covered are not answered more often": "not met",
    }


def test_a_rise_in_a_category_that_is_not_the_candidates_does_not_meet_the_first_condition(tmp_path, capsys):
    baseline = run(tmp_path, "B1")
    candidate = run(tmp_path, "C1", follow_up=["CCCCCCCCII", "CCCCCCCCII", "CCCCCCCCII"])

    markdown = compared(capsys, candidate, accepted=baseline, baseline=baseline, categories=("procedure",))

    assert figures(markdown)[("category follow_up", "Correct, of the answerable")][-1] == "rise"
    assert (conditions(markdown)[RISES], conditions(markdown)[FALLS_NOWHERE]) == ("not met", "met")
    assert "- The candidate's categories: procedure\n" in markdown


def test_the_spread_is_the_baselines_also_where_the_accepted_state_is_a_later_run(tmp_path, capsys):
    baseline = run(tmp_path, "B1")
    # The accepted state's own repetitions differ by forty points in follow-up; the baseline's ten are what counts.
    accepted = run(tmp_path, "A1", follow_up=["CCCCCCCCII", "CCCCIIIIII", "CCCCCCIIII"])
    candidate = run(tmp_path, "C1", follow_up=["CCCCCCCCII", "CCCCCCCIII", "CCCCCCCIII"])

    markdown = compared(capsys, candidate, accepted=accepted, baseline=baseline)

    assert figures(markdown)[("category follow_up", "Correct, of the answerable")] == [
        "18/30 (60%)", "22/30 (73%)", "+13.3 pp", "10.0 pp", "rise"]


def test_the_times_of_both_runs_stand_beside_the_figures_and_are_no_condition(tmp_path, capsys):
    baseline = run(tmp_path, "B1", times=(1000, 3000))
    candidate = run(tmp_path, "C1", times=(9000, 40000), follow_up=["CCCCCCCCII", "CCCCCCCCII", "CCCCCCCCII"])

    markdown = compared(capsys, candidate, accepted=baseline, baseline=baseline)

    times = {time: (accepted, of_candidate) for time, accepted, of_candidate in cells_under(
        markdown, "Times (reported: they are no condition)")}
    assert times == {
        f"{of}: {time}": ("1.0" if time.startswith("first words") else "3.0",
                          "9.0" if time.startswith("first words") else "40.0")
        for of in ("Frozen set", "Complex set")
        for time in ("first words, median (s)", "first words, 90th percentile (s)", "total, median (s)",
                     "total, 90th percentile (s)")
    }
    # Nine times as long to the first words, and every condition is met all the same.
    assert set(conditions(markdown).values()) == {"met"}
    assert len(conditions(markdown)) == 10


def failed_for_the_reranking_model(folders, id, repetition, category="follow_up"):
    """Adds to the complex set's quotes run of `folders` the decision of a question that failed because the reranking
    model did not answer."""
    failed = {
        "id": id, "repetition": repetition, "hub": "H1", "category": category, "guarding_kind": None, "covered": True,
        "rating": None, "outcome": "reranking_model_failed", "first_words_ms": None, "total_ms": 30000,
    }
    quotes = folders[1] / "quotes.jsonl"
    quotes.write_text(quotes.read_text(encoding="utf-8") + json.dumps(failed) + "\n", encoding="utf-8")


def closing(markdown):
    """What the comparison says under the conditions of "kept"."""
    return markdown.split('\n## The conditions of "kept"\n', 1)[1].split("\n## ", 1)[0].strip().splitlines()[-1]


def test_a_run_marked_to_repeat_says_so_at_the_top_of_a_comparison_it_is_part_of(tmp_path, capsys):
    baseline = run(tmp_path, "B1")
    left_out = [{"criterion": "questions left out", "passed": None, "left_out": [
        {"id": "P10", "repetition": 3, "session": "S2", "place": 2, "failed": "P09"}]}]
    candidate = run(tmp_path, "C1", follow_up=["CCCCCCCCII", "CCCCCCCCII", "CCCCCCCCI"],
                    procedure=["CCCCCCCIII", "CCCCCCCIII", "CCCCCCCII"], decisions=left_out)
    failed_for_the_reranking_model(candidate, "F10", 3)

    markdown = compared(capsys, candidate, accepted=baseline, baseline=baseline)

    top = markdown.split("\n- ", 1)[0]
    assert "Of the candidate: **To repeat: ollama/qwen3:8b on complex-questions.toml.**" in top
    assert str(candidate[1]) in top
    assert "the accepted state: **To repeat" not in markdown
    # The question that failed counts in no share: 24 correct of the 29 answers rated.
    assert figures(markdown)[("category follow_up", "Correct, of the answerable")][1] == "24/29 (83%)"
    # So does the question left out, and the run says how many of each it holds.
    assert figures(markdown)[("category procedure", "Correct, of the answerable")][1] == "21/29 (72%)"
    of_candidate = named(markdown, "The candidate")
    assert "complex-questions.toml, 26 questions, 3 repetitions, 1 left out, 1 failed for the reranking model" in (
        of_candidate)
    assert "; questions.toml, 15 questions, 3 repetitions, 0 left out, 0 failed for the reranking model" in (
        of_candidate)


def test_a_comparison_that_holds_a_run_to_repeat_does_not_say_that_every_condition_is_met(tmp_path, capsys):
    baseline = run(tmp_path, "B1")
    candidate = run(tmp_path, "C1", follow_up=["CCCCCCCCII", "CCCCCCCCII", "CCCCCCCCI"])
    failed_for_the_reranking_model(candidate, "F10", 3)

    markdown = compared(capsys, candidate, accepted=baseline, baseline=baseline)

    # Follow-up rose and nothing fell, so every condition reads met: of a run that is repeated, not counted.
    assert set(conditions(markdown).values()) == {"met"}
    assert "Every condition is met" not in markdown
    assert closing(markdown) == (
        "**The candidate's run does not count: 1 of its questions failed because the reranking model did not answer, "
        "and it is repeated.**"
    )


def test_a_baseline_or_an_accepted_state_marked_to_repeat_says_so_at_the_top_too(tmp_path, capsys):
    to_repeat = run(tmp_path, "B1", follow_up=["CCCCCIIIII", "CCCCCCIIII", "CCCCCIIII"])
    failed_for_the_reranking_model(to_repeat, "F10", 3)
    accepted = run(tmp_path, "A1")
    candidate = run(tmp_path, "C1", follow_up=["CCCCCCCCII", "CCCCCCCCII", "CCCCCCCCII"])

    of_baseline = compared(capsys, candidate, accepted=accepted, baseline=to_repeat)
    of_accepted = compared(capsys, candidate, accepted=to_repeat, baseline=accepted)

    for markdown, said in ((of_baseline, "the baseline"), (of_accepted, "the accepted state")):
        top = markdown.split("\n- ", 1)[0]
        assert f"Of {said}: **To repeat: ollama/qwen3:8b on complex-questions.toml.**" in top
        assert str(to_repeat[1]) in top
        assert markdown.count("**To repeat") == 1
        assert closing(markdown).startswith(f"**{said.capitalize()}'s run does not count: 1 of its questions failed")


def rebuilt(folders, *, mismatched=(), not_rebuilt=()):
    """Says of every decision of `folders` that its answer's sentences given were rebuilt and match the record, but
    of the answers `mismatched`, each a question and a repetition, whose rebuild does not, and of those
    `not_rebuilt`."""
    for folder in folders:
        quotes = folder / "quotes.jsonl"
        rows = [json.loads(line) for line in quotes.read_text(encoding="utf-8").splitlines()]
        for r in rows:
            answer = (r["id"], r["repetition"])
            r["sentences_given"] = (
                "mismatched" if answer in mismatched else None if answer in not_rebuilt else "rebuilt"
            )
        quotes.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return folders


def named(markdown, said):
    """The line that names a run of the comparison."""
    return next(line for line in markdown.splitlines() if line.startswith(f"- {said}:"))


def test_each_run_names_how_many_rebuilds_match_the_record_and_one_whose_rebuild_does_not_match_does_not_count(
    tmp_path, capsys
):
    baseline = rebuilt(run(tmp_path, "B1"))
    candidate = rebuilt(
        run(tmp_path, "C1", follow_up=["CCCCCCCCII", "CCCCCCCCII", "CCCCCCCCII"]),
        mismatched=[("F02", 1), ("P07", 3)],
        not_rebuilt=[("GC01", 2)],
    )

    markdown = compared(capsys, candidate, accepted=baseline, baseline=baseline)

    # The complex set: 26 questions, three times.
    of_candidate, of_baseline = named(markdown, "The candidate"), named(markdown, "The baseline")
    assert "the sentences given rebuilt and matching the record for 75 of 78 answers, not matching for 2: " in (
        of_candidate)
    assert "the sentences given rebuilt and matching the record for 45 of 45 answers, not matching for 0: " in (
        of_candidate)
    assert "the sentences given rebuilt and matching the record for 78 of 78 answers, not matching for 0: " in (
        of_baseline)
    # A candidate's run counts only if the harness's rebuild matches every record.
    assert set(conditions(markdown).values()) == {"met"}
    assert "Every condition is met" not in markdown
    assert closing(markdown) == (
        "**The candidate's run does not count: the harness's rebuild does not match the record of 2 of its answers.**"
    )


def test_runs_whose_every_rebuild_matches_the_record_and_none_to_repeat_may_meet_every_condition(tmp_path, capsys):
    baseline = rebuilt(run(tmp_path, "B1"))
    candidate = rebuilt(run(tmp_path, "C1", follow_up=["CCCCCCCCII", "CCCCCCCCII", "CCCCCCCCII"]))

    markdown = compared(capsys, candidate, accepted=baseline, baseline=baseline)

    assert closing(markdown) == "Every condition is met."
    assert "does not count" not in markdown


def test_each_run_names_how_many_questions_of_each_set_it_holds_those_left_out_or_failed_among_them(tmp_path, capsys):
    baseline = run(tmp_path, "B1")
    # Of the candidate's follow-up questions the last failed for the reranking model in every repetition, and the
    # last of procedures was left out in every one: neither has a decision that is rated.
    left_out = [{"criterion": "questions left out", "passed": None, "left_out": [
        {"id": "P10", "repetition": repetition, "session": "S2", "place": 2, "failed": "P09"}
        for repetition in (1, 2, 3)]}]
    candidate = run(tmp_path, "C1", follow_up=["CCCCCCCCI", "CCCCCCCCI", "CCCCCCCCI"],
                    procedure=["CCCCCCCII", "CCCCCCCII", "CCCCCCCII"], decisions=left_out)
    for repetition in (1, 2, 3):
        failed_for_the_reranking_model(candidate, "F10", repetition)

    markdown = compared(capsys, candidate, accepted=baseline, baseline=baseline)

    for said in ("The candidate", "The accepted state", "The baseline"):
        assert "; questions.toml, 15 questions, 3 repetitions, " in named(markdown, said)
        assert "; complex-questions.toml, 26 questions, 3 repetitions, " in named(markdown, said)
    assert "the same questions" not in markdown


def test_a_candidate_that_does_not_hold_the_questions_of_the_accepted_state_says_so_of_each_set(tmp_path, capsys):
    baseline = run(tmp_path, "B1")
    # A run of fewer questions, as a smoke: eight of the ten answerable questions of the frozen set, five of the ten
    # follow-up questions, and a guarding question the accepted state does not hold.
    candidate = run(tmp_path, "C1", frozen=["CCCCCCCC", "CCCCCCCC", "CCCCCCCC"],
                    follow_up=["CCCCC", "CCCCC", "CCCCC"], calculation=["CCC", "CCC", "CCC"])

    markdown = compared(capsys, candidate, accepted=baseline, baseline=baseline)

    top = markdown.split('\n## The conditions of "kept"\n', 1)[0]
    assert (
        "**The candidate and the accepted state do not hold the same questions of the frozen set: 2 only the accepted "
        "state holds, 0 only the candidate.**\n"
    ) in top
    assert (
        "**The candidate and the accepted state do not hold the same questions of the complex set: 5 only the accepted "
        "state holds, 1 only the candidate.**\n"
    ) in top
    assert "The baseline and the accepted state do not hold" not in markdown
    assert "; questions.toml, 13 questions, 3 repetitions, " in named(markdown, "The candidate")
    assert "; complex-questions.toml, 22 questions, 3 repetitions, " in named(markdown, "The candidate")


def test_a_baseline_that_does_not_hold_the_questions_of_the_accepted_state_says_so(tmp_path, capsys):
    accepted = run(tmp_path, "A1")
    baseline = run(tmp_path, "B1", procedure=["CCCCCCCII", "CCCCCCCII", "CCCCCCCII"])

    markdown = compared(capsys, accepted, accepted=accepted, baseline=baseline)

    assert (
        "**The baseline and the accepted state do not hold the same questions of the complex set: 1 only the accepted "
        "state holds, 0 only the baseline.**\n"
    ) in markdown
    assert "of the frozen set:" not in markdown


def test_runs_of_different_answering_models_are_compared_and_the_comparison_says_so(tmp_path, capsys):
    baseline = run(tmp_path, "B1")
    candidate = run(tmp_path, "C1", model="other", follow_up=["CCCCCCCCII", "CCCCCCCCII", "CCCCCCCCII"])

    of_two_models = compared(capsys, candidate, accepted=baseline, baseline=baseline)
    of_one_model = compared(capsys, baseline, accepted=baseline, baseline=baseline)

    top = of_two_models.split('\n## The conditions of "kept"\n', 1)[0]
    assert "\n**The three runs are not of one answering model.**\n" in top
    assert named(of_two_models, "The candidate").startswith("- The candidate: ollama/other; ")
    assert named(of_two_models, "The accepted state").startswith("- The accepted state: ollama/qwen3:8b; ")
    assert "not of one answering model" not in of_one_model


def refused(capsys, *arguments_of_compare):
    assert main(list(arguments_of_compare)) == 1
    printed = capsys.readouterr()
    assert printed.out == ""
    return printed.err


def test_a_run_that_is_not_on_both_question_sets_is_refused(tmp_path, capsys):
    baseline = run(tmp_path, "B1")
    candidate = run(tmp_path, "C1")

    said = refused(capsys, *arguments(candidate[1:], baseline, baseline))

    assert said.startswith("Stopped: the candidate is not one run on both question sets")


def test_a_run_of_more_than_one_answering_model_is_refused(tmp_path, capsys):
    baseline = run(tmp_path, "B1")
    cloud = run(tmp_path, "C1", model="other")

    said = refused(capsys, *arguments([*baseline, *cloud], baseline, baseline))

    assert said.startswith("Stopped: the candidate is not of one answering model: its folders hold ollama/other, ")


def test_a_baseline_of_one_repetition_gives_no_spread_and_is_refused(tmp_path, capsys):
    accepted = run(tmp_path, "A1")
    once = run(tmp_path, "B1", **{of: repetitions[:1] for of, repetitions in BASELINE.items()})

    said = refused(capsys, *arguments(accepted, accepted, once))

    assert said.startswith('Stopped: the baseline gives no spread of "Correct, of the answerable" for the category ')


def test_a_category_the_question_check_does_not_know_or_the_runs_do_not_hold_is_refused(tmp_path, capsys):
    baseline = run(tmp_path, "B1")

    unknown = refused(capsys, *arguments(baseline, baseline, baseline, categories=("followup",)))
    not_held = refused(capsys, *arguments(baseline, baseline, baseline, categories=("other_words",)))

    assert unknown.startswith("Stopped: followup is no category: a category is one of follow_up, other_words")
    assert not_held.startswith('Stopped: the accepted state holds no question to take "Correct, of the answerable" of')
    assert "for the category other_words" in not_held
