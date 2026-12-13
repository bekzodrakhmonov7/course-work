"""The second question file, the complex questions (spec "complex questions", "Stage 1: the question set"), as it is
committed beside the frozen file: the question check, given the file and its counts, lists no problem."""

from pathlib import Path

from evaluation.questions.check_questions import COMPLEX_SET, check

QUESTIONS = Path(__file__).resolve().parents[2] / "questions"
COMPLEX_FILE = QUESTIONS / "complex_questions.toml"


def test_the_question_check_given_the_second_file_and_its_counts_lists_no_problem():
    assert check(COMPLEX_FILE, COMPLEX_SET).problems == []
