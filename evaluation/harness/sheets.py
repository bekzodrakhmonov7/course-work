"""The raters' sheets of the rating rule (evaluation/rating_rule.md, Part 2): sheet A, the first run of both models to
every answerable question; sheet B, those of the second rater's sample; each shuffled with its own seed, without the
model, its label, the AI notice or the references; and the key (row -> model, run, record) as a file of its own,
never given to the raters. XLSX, the marks chosen from drop-downs and the rating a formula of Step 3 (the author,
25 November 2026). The harness reads the marks back and rates by `rating.rating`, the same rule."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter as _letter
from openpyxl.worksheet.datavalidation import DataValidation

from evaluation.harness.measures import first_run
from evaluation.harness.rating import INCORRECT_ENDS, agreement, rating

COLUMNS = (
    "row ID",
    "question ID",
    "question",
    "language",
    "reference answer",
    "K1",
    "K2",
    "K3",
    "accepted variants",
    "answer",
    "recorded outcome",
    "K1 mark",
    "K2 mark",
    "K3 mark",
    "C",
    "rating",
    "comment",
)
WIDTHS = {"question": 40, "reference answer": 40, "K1": 25, "K2": 25, "K3": 25, "accepted variants": 25, "answer": 70}


@dataclass(frozen=True)
class Run:
    """The first run of one model: its run folder's name, the model as its run.toml names it, its answers."""

    name: str
    model: str
    answers: list[dict]


def make_sheets(
    runs: list[Run], questions: dict[str, dict], *, sample: list[str], seed_a: int, seed_b: int, out: Path
) -> None:
    """seeds.json (the sample and both seeds, written first), sheet_a.xlsx, sheet_b.xlsx and key.json in `out`."""
    out = Path(out)
    (out / "seeds.json").write_text(
        json.dumps({"sample": sample, "seed_a": seed_a, "seed_b": seed_b}, indent=2), encoding="utf-8"
    )
    rated = [
        (run, answer)
        for run in runs
        for answer in first_run(run.answers)
        if questions[answer["id"]]["covered"]
    ]
    key = {}
    for letter, seed, chosen in (
        ("A", seed_a, rated),
        ("B", seed_b, [(run, answer) for run, answer in rated if answer["id"] in sample]),
    ):
        chosen = list(chosen)
        random.Random(seed).shuffle(chosen)
        rows = []
        for number, (run, answer) in enumerate(chosen, start=1):
            row_id = f"{letter}{number:02}"
            key[row_id] = {"question": answer["id"], "model": run.model, "run": run.name, "record_id": answer["record_id"]}
            rows.append((row_id, questions[answer["id"]], answer))
        _write_sheet(out / f"sheet_{letter.lower()}.xlsx", f"Rater {letter}", rows)
    (out / "key.json").write_text(json.dumps(key, indent=2, ensure_ascii=False), encoding="utf-8")


def _write_sheet(path: Path, title: str, rows: list[tuple[str, dict, dict]]) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = title
    sheet.append(COLUMNS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    marks = DataValidation(type="list", formula1='"R,M,W"', allow_blank=True)
    contradiction = DataValidation(type="list", formula1='"yes,no"', allow_blank=True)
    sheet.add_data_validation(marks)
    sheet.add_data_validation(contradiction)
    col = {name: index for index, name in enumerate(COLUMNS, start=1)}
    for r, (row_id, question, answer) in enumerate(rows, start=2):
        elements = question["key_elements"]
        values = {
            "row ID": row_id,
            "question ID": question["id"],
            "question": question["question"],
            "language": question["language"],
            "reference answer": question["reference_answer"],
            **{f"K{n}": element for n, element in enumerate(elements, start=1)},
            "accepted variants": "; ".join(question.get("accepted_variants", [])),
            "answer": answer.get("answer") or "",
            "recorded outcome": answer["end"].replace("_", " "),
            "rating": _rating_formula(r, len(elements), col),
        }
        for name, value in values.items():
            sheet.cell(row=r, column=col[name], value=value)
        first, last = _letter(col["K1 mark"]), _letter(col["K1 mark"] + len(elements) - 1)
        marks.add(f"{first}{r}:{last}{r}")
        contradiction.add(f"{_letter(col['C'])}{r}")
    for name, width in WIDTHS.items():
        sheet.column_dimensions[_letter(col[name])].width = width
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    sheet.freeze_panes = "C2"
    book.save(path)


def _rating_formula(r: int, elements: int, col: dict[str, int]) -> str:
    """Step 3 of the rule for row `r`, its question having `elements` key elements: empty until every one of them and
    C are marked; "incorrect" whatever the marks when the answer ended "not found", failed or was stopped."""
    outcome, c = f"{_letter(col['recorded outcome'])}{r}", f"{_letter(col['C'])}{r}"
    first = col["K1 mark"]
    span = f"{_letter(first)}{r}:{_letter(first + elements - 1)}{r}"
    ended = ",".join(f'{outcome}="{end.replace("_", " ")}"' for end in INCORRECT_ENDS)
    return (
        f'=IF(OR({ended}),"incorrect",'
        f'IF(OR(COUNTA({span})<{elements},{c}=""),"",'
        f'IF(COUNTIF({span},"W")>0,"incorrect",'
        f'IF(COUNTIF({span},"R")=0,"incorrect",'
        f'IF(AND(COUNTIF({span},"R")={elements},{c}="no"),"correct","partially correct")))))'
    )


def ratings_of(path: Path) -> dict[str, str | None]:
    """Each row's rating as Step 3 gives it from the marks the rater chose; None while a row is not wholly marked."""
    sheet = load_workbook(path).active
    header = [cell.value for cell in sheet[1]]
    ratings = {}
    for values in sheet.iter_rows(min_row=2, values_only=True):
        row = dict(zip(header, values))
        elements = sum(1 for n in (1, 2, 3) if row[f"K{n}"])
        end = (row["recorded outcome"] or "").replace(" ", "_")
        marks = [row[f"K{n} mark"] for n in range(1, elements + 1)]
        if end in INCORRECT_ENDS:
            ratings[row["row ID"]] = "incorrect"
        elif not all(marks) or row["C"] not in ("yes", "no"):
            ratings[row["row ID"]] = None
        else:
            ratings[row["row ID"]] = rating(marks, contradiction=row["C"] == "yes", end=end)
    return ratings


def agreement_of_sheets(sheet_a: Path, sheet_b: Path, key: Path) -> dict:
    """The agreement (rule, Part 2, point 8) on the answers both sheets hold, paired by the key; the disagreements
    listed by question. Refused while a row of sheet B, or its pair on sheet A, is not wholly marked."""
    key = json.loads(Path(key).read_text(encoding="utf-8"))
    a, b = ratings_of(sheet_a), ratings_of(sheet_b)
    row_a = {(k["run"], k["question"]): row for row, k in key.items() if row in a}
    pairs = []
    for row, rated_b in b.items():
        answer = (key[row]["run"], key[row]["question"])
        pairs.append((row_a[answer], row, a[row_a[answer]], rated_b))
    if unmarked := [f"{ra}/{rb}" for ra, rb, x, y in pairs if x is None or y is None]:
        raise ValueError(f"rows not wholly marked: {', '.join(unmarked)}")
    found = agreement((x, y) for _, _, x, y in pairs)
    found["disagreements"] = [
        {"question": key[rb]["question"], "row_a": ra, "row_b": rb, "a": x, "b": y}
        for ra, rb, x, y in sorted(pairs, key=lambda p: key[p[1]]["question"])
        if x != y
    ]
    return found
