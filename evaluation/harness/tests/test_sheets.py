"""The raters' sheets of the rating rule (evaluation/rating_rule.md, Part 2), on invented runs of two models."""

import hashlib
import json

import pytest
from openpyxl import load_workbook

from evaluation.harness.sheets import (
    W_KINDS,
    Run,
    agreement_of_sheets,
    correctness,
    make_sheets,
    own_sentences,
    ratings_of,
)

QUESTIONS = {
    "Q01": {
        "id": "Q01",
        "question": "When do I get my card?",
        "language": "en",
        "covered": True,
        "reference_answer": "On the first day at 8:45, at the reception of building V.",
        "key_elements": ["on the first day at 8:45", "at the reception of building V"],
        "accepted_variants": ["day one", "front desk of V"],
    },
    "Q02": {
        "id": "Q02",
        "question": "Kada gausiu kortelę?",
        "language": "lt",
        "covered": True,
        "reference_answer": "Pirmą dieną.",
        "key_elements": ["pirmą dieną"],
        "accepted_variants": [],
    },
    "Q03": {
        "id": "Q03",
        "question": "Who signs my contract?",
        "language": "en",
        "covered": True,
        "reference_answer": "The head of people.",
        "key_elements": ["the head of people"],
        "accepted_variants": [],
    },
    "U01": {"id": "U01", "question": "Is there a gym?", "language": "en", "covered": False},
}


def answers(model):
    lines = []
    for repetition in (1, 2):
        for id in QUESTIONS:
            lines.append(
                {
                    "id": id,
                    "repetition": repetition,
                    "question": QUESTIONS[id]["question"],
                    "answer": f"{model} answers {id} the {repetition}. time [1].",
                    "model_sentences": f"{model} wrote {id} the {repetition}. time [1]. In 9 days [2].",
                    "outcome": "answered",
                    "accepted": True,
                    "end": "not_found" if id == "Q03" else "answered",
                    "record_id": f"{model}-{id}-{repetition}",
                    "record_missing": False,
                    "label": {"provider": "x", "name": model},
                    "references": [{"title": "Welcome"}],
                }
            )
    return lines


RUNS = [
    Run("D3-local_abc_2026-12-01", "default", answers("local")),
    Run("D3-cloud_abc_2026-12-01", "anthropic/sonnet", answers("cloud")),
]
SEEDS = {"sample_seed": 5, "seed_a": 11, "seed_b": 12}


@pytest.fixture
def made(tmp_path):
    make_sheets(RUNS, QUESTIONS, sample=["Q02"], seeds=SEEDS, out=tmp_path)
    return tmp_path


def rows(path):
    sheet = load_workbook(path).active
    header = [cell.value for cell in sheet[1]]
    return sheet, header, [dict(zip(header, (c.value for c in row))) for row in sheet.iter_rows(min_row=2)]


def test_sheet_a_holds_the_first_run_of_both_models_to_every_answerable_question_and_nothing_of_the_model(made):
    sheet, header, found = rows(made / "sheet_A.xlsx")
    assert sheet.title == "Rater A"
    assert len(found) == 6
    assert sorted(r["question ID"] for r in found) == ["Q01", "Q01", "Q02", "Q02", "Q03", "Q03"]
    # The passage numbers stay: the answer as the asker saw it.
    assert {r["answer"] for r in found} >= {"local answers Q01 the 1. time [1].", "cloud answers Q01 the 1. time [1]."}
    text = json.dumps([list(r.values()) for r in found], default=str)
    for hidden in ("default", "anthropic", "sonnet", "D3-", "local-Q01-1", "Welcome"):
        assert hidden not in text
    q01 = next(r for r in found if r["question ID"] == "Q01")
    assert q01["K1"] == "on the first day at 8:45"
    assert q01["K2"] == "at the reception of building V"
    assert q01["K3"] is None
    assert q01["accepted variants"] == "day one; front desk of V"
    assert q01["recorded outcome"] == "answered"
    assert next(r for r in found if r["question ID"] == "Q03")["recorded outcome"] == "not found"


def test_sheet_b_holds_the_sample_of_both_models_and_says_only_rater_b(made):
    sheet, header, found = rows(made / "sheet_B.xlsx")
    assert sheet.title == "Rater B"
    assert sorted(r["question ID"] for r in found) == ["Q02", "Q02"]
    assert header == rows(made / "sheet_A.xlsx")[1]


def test_the_key_names_model_run_and_record_of_every_row_and_its_sha_256_is_written_beside_it(made):
    key = json.loads((made / "key.json").read_text(encoding="utf-8"))
    row_ids = [r["row ID"] for s in ("A", "B", "M") for r in rows(made / f"sheet_{s}.xlsx")[2]]
    assert sorted(key) == sorted(row_ids)
    q02 = [key[r] for r in key if key[r]["question"] == "Q02" and r.startswith("B")]
    assert sorted((k["model"], k["run"], k["record_id"]) for k in q02) == [
        ("anthropic/sonnet", "D3-cloud_abc_2026-12-01", "cloud-Q02-1"),
        ("default", "D3-local_abc_2026-12-01", "local-Q02-1"),
    ]
    digest = hashlib.sha256((made / "key.json").read_bytes()).hexdigest()
    assert (made / "key.json.sha256").read_text(encoding="utf-8") == f"{digest}  key.json\n"


def test_the_seeds_and_the_sample_are_written_and_the_same_seeds_give_the_same_sheets(made, tmp_path_factory):
    assert json.loads((made / "seeds.json").read_text(encoding="utf-8")) == {**SEEDS, "sample": ["Q02"]}
    again = tmp_path_factory.mktemp("again")
    make_sheets(RUNS, QUESTIONS, sample=["Q02"], seeds=SEEDS, out=again)
    assert rows(again / "sheet_A.xlsx")[2] == rows(made / "sheet_A.xlsx")[2]
    assert (again / "key.json").read_text(encoding="utf-8") == (made / "key.json").read_text(encoding="utf-8")


def test_the_marks_and_the_kinds_of_w_are_chosen_from_drop_downs_and_the_rating_is_a_formula(made):
    sheet, header, found = rows(made / "sheet_A.xlsx")
    for n in (1, 2, 3):
        assert header.index(f"K{n} W kind") == header.index(f"K{n} mark") + 1
    lists = {v.formula1 for v in sheet.data_validations.dataValidation}
    assert '"R,M,W"' in lists and '"yes,no"' in lists
    assert '"' + ",".join(W_KINDS) + '"' in lists
    assert W_KINDS == ("older version", "another value", "another hub", "right and wrong together")
    rating = header.index("rating") + 1
    assert all(str(sheet.cell(row=r, column=rating).value).startswith("=IF(") for r in range(2, 8))


def mark(path, marks_by_question):
    """Fills every row of a question with its marks, as a rater would: K1.., C, and the kinds of W by element."""
    book = load_workbook(path)
    sheet = book.active
    header = [cell.value for cell in sheet[1]]
    for row in range(2, sheet.max_row + 1):
        question = sheet.cell(row=row, column=header.index("question ID") + 1).value
        if question in marks_by_question:
            *ks, c = marks_by_question[question]
            for n, value in enumerate(ks, start=1):
                value, _, kind = value.partition(":")
                sheet.cell(row=row, column=header.index(f"K{n} mark") + 1, value=value)
                if kind:
                    sheet.cell(row=row, column=header.index(f"K{n} W kind") + 1, value=kind)
            sheet.cell(row=row, column=header.index("C") + 1, value=c)
    book.save(path)


def by_question(path):
    question_of = {r["row ID"]: r["question ID"] for r in rows(path)[2]}
    return {question_of[r]: v for r, v in ratings_of(path).items()}


def test_the_rating_of_a_row_follows_from_its_marks_and_a_row_not_marked_yet_has_none(made):
    path = made / "sheet_A.xlsx"
    mark(path, {"Q01": ("R", "M", "no"), "Q03": ("R", "no")})
    assert by_question(path) == {"Q01": "partially correct", "Q02": None, "Q03": "incorrect"}


def test_a_w_without_its_kind_leaves_the_rating_empty(made):
    path = made / "sheet_A.xlsx"
    mark(path, {"Q01": ("W", "R", "no"), "Q02": ("W:older version", "no")})
    found = by_question(path)
    assert found["Q01"] is None and found["Q02"] == "incorrect"


def test_an_answer_without_a_record_says_record_missing_and_without_text_is_incorrect(tmp_path):
    local = answers("local")
    for line in local:
        if line["id"] == "Q01" and line["repetition"] == 1:
            line.update(end=None, record_id=None, record_missing=True)
        if line["id"] == "Q02" and line["repetition"] == 1:
            line.update(end=None, record_id=None, record_missing=True, answer="")
    make_sheets([Run("L", "default", local)], QUESTIONS, sample=[], seeds=SEEDS, out=tmp_path)
    found = {r["question ID"]: r for r in rows(tmp_path / "sheet_A.xlsx")[2]}
    assert found["Q01"]["recorded outcome"] == "record missing"
    assert found["Q01"]["answer"] == "local answers Q01 the 1. time [1]."
    mark(tmp_path / "sheet_A.xlsx", {"Q01": ("R", "R", "no")})
    assert by_question(tmp_path / "sheet_A.xlsx") == {"Q01": "correct", "Q02": "incorrect", "Q03": "incorrect"}


def test_the_agreement_pairs_the_rows_of_both_sheets_by_the_key(made):
    mark(made / "sheet_A.xlsx", {"Q02": ("R", "no")})
    mark(made / "sheet_B.xlsx", {"Q02": ("R", "yes")})
    found = agreement_of_sheets(made / "sheet_A.xlsx", made / "sheet_B.xlsx", made / "key.json")
    assert found["pairs"] == 2
    assert found["identical_share"] == 0.0
    assert found["table"]["correct"]["partially correct"] == 2
    assert [d["question"] for d in found["disagreements"]] == ["Q02", "Q02"]


def test_correctness_gives_each_models_shares_the_lithuanian_apart_and_the_w_marks_by_kind(made):
    mark(
        made / "sheet_A.xlsx",
        {"Q01": ("R", "R", "no"), "Q02": ("W:another hub", "no"), "Q03": ("M", "no")},
    )
    rows_, summary = correctness(made / "sheet_A.xlsx", made / "key.json", QUESTIONS)
    local = summary["default"]["all"]
    assert local["n"] == 3
    assert local["correct"]["value"] == pytest.approx(1 / 3)
    assert local["incorrect"]["count"] == 2
    assert local["incorrect_not_found"] == 1
    assert local["w_by_kind"] == {"another hub": 1}
    assert local["criterion"] == ">= 0.80" and local["verdict"] == "not met"
    assert summary["anthropic/sonnet"]["all"]["verdict"] == "reported beside the local model"
    assert summary["default"]["lt"]["n"] == 1
    assert len(rows_) == 6 and {"row_id", "question", "model", "rating"} <= set(rows_[0])


def test_correctness_refuses_a_sheet_not_wholly_marked(made):
    with pytest.raises(ValueError, match="not wholly marked"):
        correctness(made / "sheet_A.xlsx", made / "key.json", QUESTIONS)


# The answering model's own sentences, before checking --------------------------------------------------------------


def test_sheet_m_holds_the_models_sentences_before_checking_of_the_same_answers_and_nothing_of_the_model(made):
    sheet, header, found = rows(made / "sheet_M.xlsx")
    assert sheet.title == "Model's sentences"
    assert header == rows(made / "sheet_A.xlsx")[1]
    assert sorted(r["question ID"] for r in found) == ["Q01", "Q01", "Q02", "Q02", "Q03", "Q03"]
    assert {r["answer"] for r in found} >= {"local wrote Q01 the 1. time [1]. In 9 days [2]."}
    text = json.dumps([list(r.values()) for r in found], default=str)
    for hidden in ("default", "anthropic", "sonnet", "D3-", "local-Q01-1", "Welcome", "answers Q0"):
        assert hidden not in text
    key = json.loads((made / "key.json").read_text(encoding="utf-8"))
    assert sorted(k for k in key if k.startswith("M")) == sorted(r["row ID"] for r in found)


def test_the_models_own_correctness_and_the_answers_rescued_by_quotes_are_given_per_model(made):
    # As seen: Q01 correct, Q02 correct, Q03 ended "not found". The model's own sentences: Q01 wrong, Q02 right.
    mark(made / "sheet_A.xlsx", {"Q01": ("R", "R", "no"), "Q02": ("R", "no"), "Q03": ("R", "no")})
    mark(made / "sheet_M.xlsx", {"Q01": ("W:another value", "R", "no"), "Q02": ("R", "no"), "Q03": ("R", "no")})

    rows_, summary = own_sentences(made / "sheet_A.xlsx", made / "sheet_M.xlsx", made / "key.json", QUESTIONS)

    local = summary["default"]["all"]
    assert local["n"] == 3
    assert local["correct"]["value"] == pytest.approx(1 / 3)
    assert local["incorrect"]["count"] == 2
    assert local["seen_correct"]["value"] == pytest.approx(2 / 3)
    assert local["rescued_by_quotes"] == {"count": 1, "questions": ["Q01"]}
    assert summary["default"]["lt"]["rescued_by_quotes"]["count"] == 0
    assert summary["anthropic/sonnet"]["all"]["rescued_by_quotes"]["count"] == 1
    q01 = next(r for r in rows_ if r["question"] == "Q01" and r["model"] == "default")
    assert (q01["rating"], q01["seen_rating"], q01["rescued"]) == ("incorrect", "correct", True)


def test_the_models_own_correctness_waits_for_sheet_m_wholly_marked(made):
    mark(made / "sheet_A.xlsx", {"Q01": ("R", "R", "no"), "Q02": ("R", "no"), "Q03": ("R", "no")})
    with pytest.raises(ValueError, match="sheet M is not wholly marked"):
        own_sentences(made / "sheet_A.xlsx", made / "sheet_M.xlsx", made / "key.json", QUESTIONS)
