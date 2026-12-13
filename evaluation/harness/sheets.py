"""The raters' sheets of the rating rule (evaluation/rating_rule.md, Part 2): sheet A, the first run of both models to
every answerable question; sheet B, those of the second rater's sample; each shuffled with its own seed, without the
model, its label or the AI notice: the answer as the asker saw it, its verified sentences with their quotes and the
quotes of removed sentences under their note; sheet M, the answering model's own sentences before checking of the
answers of sheet A, rated by the author by the same rule, for the model's own correctness and the answers rescued by
quotes; and
the key (row -> model, run, record) as a file of its own with its SHA-256 beside it, never given to the raters. XLSX,
the marks, C and the kind of each W chosen from drop-downs, the rating a formula of Step 3 (the author, 25 November
2026). The harness reads the marks back and rates by `rating.rating`, the same rule: the rating stays empty until every
key element, the kind of each W and C are marked."""

from __future__ import annotations

import hashlib
import json
import random
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font
from openpyxl.utils import get_column_letter as _letter
from openpyxl.worksheet.datavalidation import DataValidation

from evaluation.harness.measures import SUBSETS, end_shown, first_run
from evaluation.harness.rating import INCORRECT_ENDS, RATINGS, agreement, rating

# The kinds of a W (B6, Part 2, point 7; Part 1, Step 1), one required for each element marked W.
W_KINDS = ("older version", "another value", "another hub", "right and wrong together")
ELEMENTS = (1, 2, 3)
COLUMNS = (
    "row ID",
    "question ID",
    "question",
    "language",
    "reference answer",
    *(f"K{n}" for n in ELEMENTS),
    "accepted variants",
    "answer",
    "recorded outcome",
    *(column for n in ELEMENTS for column in (f"K{n} mark", f"K{n} W kind")),
    "C",
    "rating",
    "comment",
)
WIDTHS = {"question": 40, "reference answer": 40, "K1": 25, "K2": 25, "K3": 25, "accepted variants": 25, "answer": 70}
# Table 12: correct for >= 80% of the answerable questions, for the local model; the cloud model reported beside it.
CORRECT_CRITERION = 0.80
LOCAL_MODEL = "default"


@dataclass(frozen=True)
class Run:
    """The first run of one model: its run folder's name, the model as its run.toml names it, its answers."""

    name: str
    model: str
    answers: list[dict]


def make_sheets(runs: list[Run], questions: dict[str, dict], *, sample: list[str], seeds: dict, out: Path) -> None:
    """In `out`: seeds.json (the seeds and the sample, written first), sheet_A.xlsx, sheet_B.xlsx, sheet_M.xlsx,
    key.json and key.json.sha256."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "seeds.json").write_text(json.dumps({**seeds, "sample": sample}, indent=2), encoding="utf-8")
    rated = [(run, answer) for run in runs for answer in first_run(run.answers) if questions[answer["id"]]["covered"]]
    key = {}
    draw_a = random.Random(seeds["seed_a"])
    # Sheet M, the model's sentences before checking, is shuffled by the next draw of sheet A's seed: no seed is added
    # to those committed, and its rows do not stand in the order of their seen answers.
    for letter, title, draw, chosen, text in (
        ("A", "Rater A", draw_a, rated, "answer"),
        ("B", "Rater B", random.Random(seeds["seed_b"]), [(r, a) for r, a in rated if a["id"] in sample], "answer"),
        ("M", "Model's sentences", draw_a, rated, "model_sentences"),
    ):
        chosen = list(chosen)
        draw.shuffle(chosen)
        rows = []
        for number, (run, answer) in enumerate(chosen, start=1):
            row_id = f"{letter}{number:02}"
            key[row_id] = {
                "question": answer["id"],
                "model": run.model,
                "run": run.name,
                "record_id": answer.get("record_id"),
            }
            rows.append((row_id, questions[answer["id"]], {**answer, "answer": answer.get(text)}))
        _write_sheet(out / f"sheet_{letter}.xlsx", title, rows)
    written = json.dumps(key, indent=2, ensure_ascii=False).encode("utf-8")
    (out / "key.json").write_bytes(written)
    (out / "key.json.sha256").write_text(f"{hashlib.sha256(written).hexdigest()}  key.json\n", encoding="utf-8")


def _write_sheet(path: Path, title: str, rows: list[tuple[str, dict, dict]]) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = title
    sheet.append(COLUMNS)
    for cell in sheet[1]:
        cell.font = Font(bold=True)
    marks = DataValidation(type="list", formula1='"R,M,W"', allow_blank=True)
    kinds = DataValidation(type="list", formula1='"' + ",".join(W_KINDS) + '"', allow_blank=True)
    contradiction = DataValidation(type="list", formula1='"yes,no"', allow_blank=True)
    for validation in (marks, kinds, contradiction):
        sheet.add_data_validation(validation)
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
            "recorded outcome": end_shown(answer),
            "rating": _rating_formula(r, len(elements), col),
        }
        for name, value in values.items():
            sheet.cell(row=r, column=col[name], value=value)
        for n in range(1, len(elements) + 1):
            marks.add(f"{_letter(col[f'K{n} mark'])}{r}")
            kinds.add(f"{_letter(col[f'K{n} W kind'])}{r}")
        contradiction.add(f"{_letter(col['C'])}{r}")
    for name, width in WIDTHS.items():
        sheet.column_dimensions[_letter(col[name])].width = width
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    sheet.freeze_panes = "C2"
    book.save(path)


def _rating_formula(r: int, elements: int, col: dict[str, int]) -> str:
    """Step 3 of the rule for row `r`, its question having `elements` key elements: "incorrect" whatever the marks
    when the answer ended "not found", failed or was stopped, or has no text; else empty until every element, the kind
    of each W, and C are marked."""

    def cell(name: str) -> str:
        return f"{_letter(col[name])}{r}"

    outcome, c, answer = cell("recorded outcome"), cell("C"), cell("answer")
    marks = [cell(f"K{n} mark") for n in range(1, elements + 1)]
    kinds = [cell(f"K{n} W kind") for n in range(1, elements + 1)]
    ended = ",".join(f'{outcome}="{end.replace("_", " ")}"' for end in INCORRECT_ENDS)
    unmarked = ",".join([*(f'{m}=""' for m in marks), *(f'AND({m}="W",{k}="")' for m, k in zip(marks, kinds)), f'{c}=""'])

    def count(value: str) -> str:
        return "+".join(f'({m}="{value}")' for m in marks)

    return (
        f'=IF(OR({ended},LEN({answer})=0),"incorrect",'
        f'IF(OR({unmarked}),"",'
        f'IF(({count("W")})>0,"incorrect",'
        f'IF(({count("R")})=0,"incorrect",'
        f'IF(AND(({count("R")})={elements},{c}="no"),"correct","partially correct")))))'
    )


def _read(path: Path) -> list[dict]:
    sheet = load_workbook(path).active
    header = [cell.value for cell in sheet[1]]
    return [dict(zip(header, values)) for values in sheet.iter_rows(min_row=2, values_only=True)]


def _rating_of(row: dict) -> str | None:
    elements = sum(1 for n in ELEMENTS if row[f"K{n}"])
    end = (row["recorded outcome"] or "").replace(" ", "_")
    marks = [row[f"K{n} mark"] for n in range(1, elements + 1)]
    if end in INCORRECT_ENDS or not row["answer"]:
        return "incorrect"
    if not all(marks) or row["C"] not in ("yes", "no"):
        return None
    if any(row[f"K{n} mark"] == "W" and not row[f"K{n} W kind"] for n in range(1, elements + 1)):
        return None
    return rating(marks, contradiction=row["C"] == "yes", end=end)


def ratings_of(path: Path) -> dict[str, str | None]:
    """Each row's rating as Step 3 gives it from the marks the rater chose; None while a row is not wholly marked."""
    return {row["row ID"]: _rating_of(row) for row in _read(path)}


def agreement_of_sheets(sheet_a: Path, sheet_b: Path, key: Path) -> dict:
    """The agreement (rule, Part 2, point 8) on the answers both sheets hold, paired by the key; the disagreements
    listed by question. Refused while a row of sheet B, or its pair on sheet A, is not wholly marked."""
    key = json.loads(Path(key).read_text(encoding="utf-8"))
    a, b = ratings_of(sheet_a), ratings_of(sheet_b)
    row_a = {(k["run"], k["question"]): row for row, k in key.items() if row in a}
    pairs = [(row_a[(key[row]["run"], key[row]["question"])], row) for row in b]
    pairs = [(ra, rb, a[ra], b[rb]) for ra, rb in pairs]
    if unmarked := [f"{ra}/{rb}" for ra, rb, x, y in pairs if x is None or y is None]:
        raise ValueError(f"rows not wholly marked: {', '.join(unmarked)}")
    found = agreement((x, y) for _, _, x, y in pairs)
    found["disagreements"] = [
        {"question": key[rb]["question"], "row_a": ra, "row_b": rb, "a": x, "b": y}
        for ra, rb, x, y in sorted(pairs, key=lambda p: key[p[1]]["question"])
        if x != y
    ]
    return found


def correctness(sheet_a: Path, key: Path, questions: dict[str, dict]) -> tuple[list[dict], dict]:
    """The results of B6, Part 2, point 7, from sheet A and the key: for each model, the shares of correct, partially
    correct and incorrect answers, how many incorrect ones ended "not found", the W marks by kind; the Lithuanian
    subset apart. The criterion is judged for the local model; the cloud model is reported beside it."""
    key = json.loads(Path(key).read_text(encoding="utf-8"))
    rows = []
    for row in _read(sheet_a):
        found = _rating_of(row)
        elements = sum(1 for n in ELEMENTS if row[f"K{n}"])
        rows.append(
            {
                "row_id": row["row ID"],
                "question": row["question ID"],
                "language": row["language"],
                "model": key[row["row ID"]]["model"],
                "run": key[row["row ID"]]["run"],
                "record_id": key[row["row ID"]]["record_id"],
                "recorded_outcome": row["recorded outcome"],
                "rating": found,
                "w_kinds": "; ".join(
                    row[f"K{n} W kind"] or "" for n in range(1, elements + 1) if row[f"K{n} mark"] == "W"
                ),
            }
        )
    if unmarked := [r["row_id"] for r in rows if r["rating"] is None]:
        raise ValueError(f"sheet A is not wholly marked: {', '.join(unmarked)}")
    return rows, _summary(rows, questions)


def own_sentences(sheet_a: Path, sheet_m: Path, key: Path, questions: dict[str, dict]) -> tuple[list[dict], dict]:
    """The two figures of the answering model's own sentences (the rule, Part 2, point 7): for each model, the shares
    of its sentences before checking rated correct, partially correct and incorrect (sheet M), beside the share correct
    as seen (sheet A), and the answers rescued by quotes: incorrect by the model's sentences, correct as seen."""
    key = json.loads(Path(key).read_text(encoding="utf-8"))
    seen_by = {(key[row]["run"], key[row]["question"]): found for row, found in ratings_of(sheet_a).items()}
    rows = []
    for row in _read(sheet_m):
        of = key[row["row ID"]]
        own, seen = _rating_of(row), seen_by[(of["run"], of["question"])]
        rows.append(
            {
                "row_id": row["row ID"],
                "question": row["question ID"],
                "language": row["language"],
                "model": of["model"],
                "run": of["run"],
                "record_id": of["record_id"],
                "recorded_outcome": row["recorded outcome"],
                "rating": own,
                "seen_rating": seen,
                "rescued": own == "incorrect" and seen == "correct",
            }
        )
    for letter, field in (("M", "rating"), ("A", "seen_rating")):
        if unmarked := [r["row_id"] for r in rows if r[field] is None]:
            raise ValueError(f"sheet {letter} is not wholly marked: {', '.join(unmarked)}")
    summary = {}
    for model in sorted({r["model"] for r in rows}):
        summary[model] = {}
        for subset, belongs in SUBSETS.items():
            of = [r for r in rows if r["model"] == model and belongs(questions[r["question"]])]
            counts = Counter(r["rating"] for r in of)
            seen = sum(r["seen_rating"] == "correct" for r in of)
            rescued = [r["question"] for r in of if r["rescued"]]
            summary[model][subset] = {
                "n": len(of),
                **{found: {"count": counts[found], "value": counts[found] / len(of) if of else None} for found in RATINGS},
                "seen_correct": {"count": seen, "value": seen / len(of) if of else None},
                "rescued_by_quotes": {"count": len(rescued), "questions": sorted(rescued)},
            }
    return rows, summary


def _summary(rows: list[dict], questions: dict[str, dict]) -> dict:
    summary = {}
    for model in sorted({r["model"] for r in rows}):
        summary[model] = {}
        for subset, belongs in SUBSETS.items():
            of = [r for r in rows if r["model"] == model and belongs(questions[r["question"]])]
            counts = Counter(r["rating"] for r in of)
            shares = {
                found: {"count": counts[found], "value": counts[found] / len(of) if of else None} for found in RATINGS
            }
            value = shares["correct"]["value"]
            if model == LOCAL_MODEL:
                verdict = "no answers" if value is None else "met" if value >= CORRECT_CRITERION else "not met"
            else:
                verdict = "reported beside the local model"
            summary[model][subset] = {
                "n": len(of),
                **shares,
                "incorrect_not_found": sum(
                    r["rating"] == "incorrect" and r["recorded_outcome"] == "not found" for r in of
                ),
                "w_by_kind": dict(Counter(kind for r in of for kind in r["w_kinds"].split("; ") if kind)),
                "criterion": f">= {CORRECT_CRITERION:.2f}",
                "verdict": verdict,
            }
    return summary
