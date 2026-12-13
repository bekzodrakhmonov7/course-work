"""The rating rule (evaluation/rating_rule.md): a rating follows from the marks, and the agreement of two raters."""

import pytest

from evaluation.harness.rating import agreement, rating, second_rater_sample


# The six examples of the rule, Part 1: the marks of K1 and K2, C, the recorded end, and the rating the rule gives.
@pytest.mark.parametrize(
    ("marks", "contradiction", "end", "expected"),
    [
        (["R", "R"], False, "answered", "correct"),  # 1
        (["M", "R"], False, "answered", "partially correct"),  # 2
        (["W", "R"], False, "answered", "incorrect"),  # 3
        (["R", "R"], True, "answered", "partially correct"),  # 4
        (["M", "M"], False, "not_found", "incorrect"),  # 5
        (["R", "R"], False, "answered", "correct"),  # 6: in Lithuanian, the language is not rated
    ],
)
def test_the_six_examples_of_the_rule(marks, contradiction, end, expected):
    assert rating(marks, contradiction=contradiction, end=end) == expected


def test_an_answer_with_no_right_element_is_incorrect():
    assert rating(["M", "M"], contradiction=False, end="answered") == "incorrect"


def test_an_answer_that_failed_or_was_stopped_is_incorrect_whatever_its_marks():
    assert rating(["R"], contradiction=False, end="failed") == "incorrect"
    assert rating(["R"], contradiction=False, end="stopped") == "incorrect"


def test_an_unsupported_answer_is_rated_like_any_other():
    assert rating(["R", "R"], contradiction=False, end="unsupported") == "correct"


def test_a_mark_that_is_not_R_M_or_W_is_refused():
    with pytest.raises(ValueError):
        rating(["R", "X"], contradiction=False, end="answered")


def test_agreement_gives_the_identical_share_the_3_by_3_table_and_cohens_kappa():
    # A worked example: 20 both correct, 5 A correct B incorrect, 10 A incorrect B correct, 15 both incorrect.
    # p_o = 35/50 = 0.7; p_e = 0.5 * 0.6 + 0.5 * 0.4 = 0.5; kappa = (0.7 - 0.5) / 0.5 = 0.4.
    pairs = (
        [("correct", "correct")] * 20
        + [("correct", "incorrect")] * 5
        + [("incorrect", "correct")] * 10
        + [("incorrect", "incorrect")] * 15
    )
    found = agreement(pairs)
    assert found["pairs"] == 50
    assert found["identical_share"] == pytest.approx(0.7)
    assert found["kappa"] == pytest.approx(0.4)
    assert found["table"]["correct"] == {"correct": 20, "partially correct": 0, "incorrect": 5}
    assert found["table"]["incorrect"] == {"correct": 10, "partially correct": 0, "incorrect": 15}
    assert found["table"]["partially correct"] == {"correct": 0, "partially correct": 0, "incorrect": 0}


def test_kappa_is_undefined_when_both_raters_give_one_rating_only():
    found = agreement([("correct", "correct")] * 40)
    assert found["identical_share"] == 1.0
    assert found["kappa"] is None


def questions_file(tmp_path):
    """An invented question file of the shape of questions.toml: 8 answerable in Lithuanian, 32 in English, 3 not
    covered."""
    entries = []
    for number in range(1, 41):
        language = "lt" if number <= 8 else "en"
        entries.append(f'[[questions]]\nid = "Q{number:02}"\nlanguage = "{language}"\ncovered = true\n')
    for number in range(1, 4):
        entries.append(f'[[questions]]\nid = "U{number:02}"\nlanguage = "lt"\ncovered = false\n')
    path = tmp_path / "questions.toml"
    path.write_text("\n".join(entries), encoding="utf-8")
    return path


def test_the_second_raters_sample_is_4_lithuanian_and_16_english_answerable_questions(tmp_path):
    sample = second_rater_sample(questions_file(tmp_path), seed=7)
    assert len(sample) == 20
    assert len(set(sample)) == 20
    assert sum(int(q[1:]) <= 8 for q in sample) == 4
    assert all(q.startswith("Q") for q in sample)


def test_the_second_raters_sample_is_the_same_for_the_same_seed(tmp_path):
    path = questions_file(tmp_path)
    assert second_rater_sample(path, seed=7) == second_rater_sample(path, seed=7)
    assert second_rater_sample(path, seed=7) != second_rater_sample(path, seed=8)
