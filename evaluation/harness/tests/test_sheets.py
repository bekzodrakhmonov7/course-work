"""The raters' sheets of the rating rule (evaluation/rating_rule.md, Part 2), on invented runs of two models."""

import json

import pytest
from openpyxl import load_workbook

from evaluation.harness.sheets import Run, agreement_of_sheets, make_sheets, ratings_of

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
                    "end": "not_found" if id == "Q03" else "answered",
                    "record_id": f"{model}-{id}-{repetition}",
                    "label": {"provider": "x", "name": model},
                    "references": [{"title": "Welcome"}],
                }
            )
    return lines


RUNS = [Run("D3-local_abc_2026-12-01", "default", answers("local")), Run("D3-cloud_abc_2026-12-01", "anthropic/sonnet", answers("cloud"))]


@pytest.fixture
def made(tmp_path):
    make_sheets(RUNS, QUESTIONS, sample=["Q02"], seed_a=11, seed_b=12, out=tmp_path)
    return tmp_path


def rows(path):
    sheet = load_workbook(path).active
    header = [cell.value for cell in sheet[1]]
    return sheet, header, [dict(zip(header, (c.value for c in row))) for row in sheet.iter_rows(min_row=2)]


def test_sheet_a_holds_the_first_run_of_both_models_to_every_answerable_question_and_nothing_of_the_model(made):
    sheet, header, found = rows(made / "sheet_a.xlsx")
    assert sheet.title == "Rater A"
    assert len(found) == 6
    assert sorted(r["question ID"] for r in found) == ["Q01", "Q01", "Q02", "Q02", "Q03", "Q03"]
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
    sheet, header, found = rows(made / "sheet_b.xlsx")
    assert sheet.title == "Rater B"
    assert sorted(r["question ID"] for r in found) == ["Q02", "Q02"]
    assert header == rows(made / "sheet_a.xlsx")[1]


def test_the_key_names_model_run_and_record_of_every_row_and_is_a_file_of_its_own(made):
    key = json.loads((made / "key.json").read_text(encoding="utf-8"))
    row_ids = [r["row ID"] for r in rows(made / "sheet_a.xlsx")[2] + rows(made / "sheet_b.xlsx")[2]]
    assert sorted(key) == sorted(row_ids)
    q02 = [key[r] for r in key if key[r]["question"] == "Q02" and r.startswith("B")]
    assert sorted((k["model"], k["run"], k["record_id"]) for k in q02) == [
        ("anthropic/sonnet", "D3-cloud_abc_2026-12-01", "cloud-Q02-1"),
        ("default", "D3-local_abc_2026-12-01", "local-Q02-1"),
    ]


def test_the_seeds_and_the_sample_are_written_and_the_same_seeds_give_the_same_sheets(made, tmp_path_factory):
    assert json.loads((made / "seeds.json").read_text(encoding="utf-8")) == {
        "sample": ["Q02"],
        "seed_a": 11,
        "seed_b": 12,
    }
    again = tmp_path_factory.mktemp("again")
    make_sheets(RUNS, QUESTIONS, sample=["Q02"], seed_a=11, seed_b=12, out=again)
    assert rows(again / "sheet_a.xlsx")[2] == rows(made / "sheet_a.xlsx")[2]
    assert (again / "key.json").read_text(encoding="utf-8") == (made / "key.json").read_text(encoding="utf-8")


def test_the_marks_are_chosen_from_drop_downs_and_the_rating_is_a_formula(made):
    sheet, header, found = rows(made / "sheet_a.xlsx")
    lists = {v.formula1: str(v.sqref) for v in sheet.data_validations.dataValidation}
    assert '"R,M,W"' in lists and '"yes,no"' in lists
    rating = header.index("rating") + 1
    assert all(str(sheet.cell(row=r, column=rating).value).startswith("=IF(") for r in range(2, 8))


def mark(path, marks_by_question):
    """Fills every row of a question with its marks (K1.., C), as a rater would."""
    book = load_workbook(path)
    sheet = book.active
    header = [cell.value for cell in sheet[1]]
    for row in range(2, sheet.max_row + 1):
        question = sheet.cell(row=row, column=header.index("question ID") + 1).value
        if question in marks_by_question:
            *ks, c = marks_by_question[question]
            for n, value in enumerate(ks, start=1):
                sheet.cell(row=row, column=header.index(f"K{n} mark") + 1, value=value)
            sheet.cell(row=row, column=header.index("C") + 1, value=c)
    book.save(path)


def test_the_rating_of_a_row_follows_from_its_marks_and_a_row_not_marked_yet_has_none(made):
    path = made / "sheet_a.xlsx"
    mark(path, {"Q01": ("R", "M", "no"), "Q03": ("R", "no")})
    question_of = {r["row ID"]: r["question ID"] for r in rows(path)[2]}
    ratings = {question_of[r]: v for r, v in ratings_of(path).items()}
    assert ratings == {"Q01": "partially correct", "Q02": None, "Q03": "incorrect"}


def test_the_agreement_pairs_the_rows_of_both_sheets_by_the_key(made):
    mark(made / "sheet_a.xlsx", {"Q02": ("R", "no")})
    mark(made / "sheet_b.xlsx", {"Q02": ("R", "yes")})
    found = agreement_of_sheets(made / "sheet_a.xlsx", made / "sheet_b.xlsx", made / "key.json")
    assert found["pairs"] == 2
    assert found["identical_share"] == 0.0
    assert found["table"]["correct"]["partially correct"] == 2
    assert [d["question"] for d in found["disagreements"]] == ["Q02", "Q02"]
