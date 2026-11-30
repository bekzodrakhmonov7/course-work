"""The measuring commands over invented run folders: no wiki, no container and no model is asked."""

import csv
import json

import pytest

from evaluation.harness import measuring
from evaluation.harness.__main__ import main


def questions_toml():
    """40 answerable questions as the frozen set has them, Q01-Q08 in Lithuanian, and one not covered."""
    entries = [
        f'[[questions]]\nid = "Q{n:02}"\nhub = "H1"\nlanguage = "{"lt" if n <= 8 else "en"}"\ncovered = true\n'
        f'source = "P1-03"\nquestion = "Q{n:02}?"\nreference_answer = "Now."\nkey_elements = ["now"]\n'
        "accepted_variants = []\n"
        for n in range(1, 41)
    ]
    entries.append('[[questions]]\nid = "U01"\nhub = "H1"\nlanguage = "en"\ncovered = false\nquestion = "Gym?"\n')
    return "\n".join(entries)


def line(id, repetition, end="answered", hit=True, first=1000, total=3000):
    return {
        "id": id,
        "table": "questions",
        "repetition": repetition,
        "asker": "newcomer",
        "hub": "H1",
        "question": f"{id}?",
        "session_id": f"s-{id}-{repetition}",
        "accepted": True,
        "outcome": "answered",
        "answer": f"Answer {id} [1].",
        "end": end,
        "record_id": f"r-{id}-{repetition}",
        "record_missing": False,
        "found": [{"passage_id": f"p-{id}", "page_version_id": "pv-1" if hit else "other"}],
        "search_ms": 100,
        "first_words_ms": first,
        "total_ms": total,
        "model_sentences": f"Answer {id} [1].",
        "removed": [{"text": "In 9 days [1].", "quote_numbers": [1], "reason": "number", "probability": None}]
        if id == "Q01"
        else [],
    }


@pytest.fixture
def ask_folder(tmp_path):
    """An invented load and an invented ask run of the local model."""
    load = tmp_path / "L_abc_2026-12-01"
    load.mkdir()
    (load / "identifiers.json").write_text(
        json.dumps(
            {
                "accounts": {"newcomer": "u-1"},
                "hubs": {"H1": "h-1"},
                "items": {"P1-03": {"versions": {"1": "pv-1"}}},
            }
        ),
        encoding="utf-8",
    )
    questions = tmp_path / "questions.toml"
    questions.write_text(questions_toml(), encoding="utf-8")
    folder = tmp_path / "D3local_abc_2026-12-01"
    folder.mkdir()
    (folder / "run.toml").write_text(
        f'run = "D3local"\nmodel = "default"\nload = {json.dumps(str(load))}\nquestions = {json.dumps(str(questions))}\n',
        encoding="utf-8",
    )
    lines = [
        line("Q01", 1),
        line("Q09", 1, hit=False),
        line("U01", 1, end="not_found"),
        *(line(q, r, first=5000 if q == "Q09" else 1000) for r in (2, 3) for q in ("Q01", "Q09", "U01")),
    ]
    (folder / "answers.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines), encoding="utf-8")
    return folder


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def test_measure_writes_each_measure_as_a_csv_per_answer_and_a_json_summary(ask_folder):
    assert main(["measure", "--folder", str(ask_folder)]) == 0
    hit = json.loads((ask_folder / "source_hit_rate.json").read_text(encoding="utf-8"))
    assert hit["all"]["value"] == 0.5 and hit["all"]["verdict"] == "not met"
    assert [r["id"] for r in read_csv(ask_folder / "source_hit_rate.csv")] == ["Q01", "Q09"]
    not_found = json.loads((ask_folder / "not_found.json").read_text(encoding="utf-8"))
    assert not_found["all"]["value"] == 1.0
    timed = json.loads((ask_folder / "times.json").read_text(encoding="utf-8"))
    assert timed["answerable"]["all"]["first_words_within_4_s"]["value"] == 0.5
    assert len(read_csv(ask_folder / "times.csv")) == 6
    removed = json.loads((ask_folder / "removed_sentences.json").read_text(encoding="utf-8"))
    assert removed["all"]["removed"] == {"number": 1, "checking": 0, "unchecked": 0}
    assert [(r["id"], r["number"]) for r in read_csv(ask_folder / "removed_sentences.csv")] == [
        ("Q01", "1"),
        ("Q09", "0"),
        ("U01", "0"),
    ]


def test_passages_writes_the_texts_read_in_the_api_container_and_the_ids_not_read(ask_folder, monkeypatch):
    def obtain(requests, command):
        assert command == "the API container's python"
        return {"database_account": "wiki_api", "texts": {"Q01#1": {"p-Q01": "Text one."}}, "errors": {}}

    monkeypatch.setattr(measuring, "obtain", obtain)
    assert main(["passages", "--folder", str(ask_folder), "--api-python", "the API container's python"]) == 0
    written = json.loads((ask_folder / "passages.json").read_text(encoding="utf-8"))
    assert written["database_account"] == "wiki_api"
    assert written["texts"]["Q01#1"] == {"p-Q01": "Text one."}
    assert {"key": "Q09#1", "passage_ids": ["p-Q09"]} in written["not_read"]
    assert written["read_at"]


def test_faithfulness_writes_its_rows_its_summary_and_the_judges_environment(ask_folder, monkeypatch):
    (ask_folder / "passages.json").write_text(
        json.dumps({"texts": {"Q01#1": {"p-Q01": "One."}, "Q09#1": {"p-Q09": "Two."}}}), encoding="utf-8"
    )
    monkeypatch.setattr(
        measuring, "ragas_judge", lambda: (lambda q, a, c: 0.9, {"judge": "claude-opus-5-5", "ragas": "0.4.4"})
    )
    assert main(["faithfulness", "--folder", str(ask_folder)]) == 0
    summary = json.loads((ask_folder / "faithfulness.json").read_text(encoding="utf-8"))
    assert summary["value"] == 0.9 and summary["n"] == 2 and summary["ragas"] == "0.4.4"
    assert len(read_csv(ask_folder / "faithfulness.csv")) == 2
    assert (ask_folder / "judge_environment.txt").read_text(encoding="utf-8").startswith("judge = claude-opus-5-5\n")


def test_faithfulness_needs_the_passages_read_first(ask_folder, capsys):
    assert main(["faithfulness", "--folder", str(ask_folder)]) == 1
    assert "passages" in capsys.readouterr().err


def test_sheets_refuse_without_seeds_neither_given_nor_in_the_seeds_file(ask_folder, tmp_path, capsys):
    code = main(
        ["sheets", "--run", "D3sheets", "--first", str(ask_folder), "--second", str(ask_folder),
         "--seeds", str(tmp_path / "no-seeds.json"), "--runs", str(tmp_path / "runs")]
    )
    assert code == 1
    assert "seed" in capsys.readouterr().err
    assert not (tmp_path / "runs").exists()


def test_sheets_are_made_under_the_runs_sheets_folder_with_the_seeds_of_the_seeds_file(ask_folder, tmp_path):
    seeds = tmp_path / "seeds.json"
    seeds.write_text(json.dumps({"sample_seed": 3, "seed_a": 4, "seed_b": 5}), encoding="utf-8")
    runs = tmp_path / "runs"
    code = main(
        ["sheets", "--run", "D3sheets", "--first", str(ask_folder), "--second", str(ask_folder),
         "--seeds", str(seeds), "--runs", str(runs), "--seed-b", "6"]
    )
    assert code == 0
    [folder] = runs.iterdir()
    assert folder.name.startswith("D3sheets_")
    sheets = folder / "sheets"
    assert {p.name for p in sheets.iterdir()} >= {"sheet_A.xlsx", "sheet_B.xlsx", "key.json", "key.json.sha256"}
    used = json.loads((sheets / "seeds.json").read_text(encoding="utf-8"))
    assert (used["sample_seed"], used["seed_a"], used["seed_b"]) == (3, 4, 6)
    assert len(used["sample"]) == 20


def test_sheets_read_the_committed_seeds_file_by_default(ask_folder, tmp_path):
    runs = tmp_path / "runs"
    assert main(["sheets", "--run", "S", "--first", str(ask_folder), "--second", str(ask_folder), "--runs", str(runs)]) == 0
    [folder] = runs.iterdir()
    used = json.loads((folder / "sheets" / "seeds.json").read_text(encoding="utf-8"))
    assert (used["sample_seed"], used["seed_a"], used["seed_b"]) == (1088056418, 3770966943, 956188670)


def test_rating_writes_correctness_and_waits_for_sheets_b_and_m_before_the_agreement_and_the_models_own(
    ask_folder, tmp_path
):
    seeds = tmp_path / "seeds.json"
    seeds.write_text(json.dumps({"sample_seed": 3, "seed_a": 4, "seed_b": 5}), encoding="utf-8")
    runs = tmp_path / "runs"
    main(["sheets", "--run", "S", "--first", str(ask_folder), "--second", str(ask_folder), "--seeds", str(seeds),
          "--runs", str(runs)])
    [folder] = runs.iterdir()
    mark_all(folder / "sheets" / "sheet_A.xlsx", "R")
    questions = ask_folder.parent / "questions.toml"
    assert main(["rating", "--sheets", str(folder / "sheets"), "--questions", str(questions)]) == 0
    summary = json.loads((folder / "correctness.json").read_text(encoding="utf-8"))
    assert summary["default"]["all"]["correct"]["value"] == 1.0
    assert not (folder / "agreement.json").exists()
    assert not (folder / "model_sentences.json").exists()

    mark_all(folder / "sheets" / "sheet_M.xlsx", "W", kind="another value")
    assert main(["rating", "--sheets", str(folder / "sheets"), "--questions", str(questions)]) == 0
    own = json.loads((folder / "model_sentences.json").read_text(encoding="utf-8"))
    assert own["default"]["all"]["correct"]["value"] == 0.0
    # Q01 and Q09 of the first run, twice: both runs given are the same folder.
    assert own["default"]["all"]["rescued_by_quotes"]["count"] == 4
    assert len(read_csv(folder / "model_sentences.csv")) == 4


def mark_all(path, value, kind=None):
    from openpyxl import load_workbook

    book = load_workbook(path)
    sheet = book.active
    header = [cell.value for cell in sheet[1]]
    for row in range(2, sheet.max_row + 1):
        sheet.cell(row=row, column=header.index("K1 mark") + 1, value=value)
        if kind:
            sheet.cell(row=row, column=header.index("K1 W kind") + 1, value=kind)
        sheet.cell(row=row, column=header.index("C") + 1, value="no")
    book.save(path)
