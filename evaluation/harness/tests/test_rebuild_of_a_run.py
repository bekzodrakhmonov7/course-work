"""The `sentences-given` command on the folder of an ask run, through the harness's entry point with an invented API
container: the folder then says whether the rebuild matched every record."""

import json

import pytest

from evaluation.harness import sentences_given
from evaluation.harness.__main__ import main

REBUILT = {
    "reranking_model": "bge-reranker",
    "found": [{"passage_id": "p1", "text": "Weeks are six. Ask your lead."}],
    "given": [{"number": 1, "text": "Weeks are six.", "passage_id": "p1", "score": 0.9, "given_as": "chosen"}],
}


def answer(question_id: str, **more) -> dict:
    """An answer of an ask run with its question record, as answers.jsonl keeps it."""
    line = {
        "id": question_id, "repetition": 1, "hub": "H1", "asker": "newcomer", "question": "How long is a sprint?",
        "session_id": f"session-{question_id}", "accepted": True, "end": "answered", "model": "qwen3:8b",
        "reranking_model": "bge-reranker", "reranking_scores": [0.9], "found": [{"passage_id": "p1"}],
        "references": [{"number": 1, "content": "Weeks are six."}],
    }
    return {**line, **more}


def rebuilt_folder(tmp_path, monkeypatch, answers: list[dict], container: dict) -> dict:
    """What `sentences-given` writes into the folder of an ask run of `answers`, the API container answering with
    `container`."""
    load = tmp_path / "load"
    load.mkdir()
    identifiers = {"hubs": {"H1": "hub-1"}, "accounts": {"newcomer": "user-1"}}
    (load / "identifiers.json").write_text(json.dumps(identifiers), encoding="utf-8")
    folder = tmp_path / "asked"
    folder.mkdir()
    (folder / "run.toml").write_text(f"load = {json.dumps(str(load))}\n", encoding="utf-8")
    (folder / "answers.jsonl").write_text("".join(json.dumps(line) + "\n" for line in answers), encoding="utf-8")
    answered = {"database_account": "wiki_api", **container}
    monkeypatch.setattr(sentences_given, "obtain", lambda requests, command, numbers: answered)

    assert main(["sentences-given", "--folder", str(folder), "--api-python", "the API container's python"]) == 0

    return json.loads((folder / "sentences_given.json").read_text(encoding="utf-8"))


def test_a_rebuild_that_matches_every_record_is_written_as_such_into_the_run_folder(tmp_path, monkeypatch):
    container = {"rebuilt": {"Q01#1": REBUILT, "Q02#1": REBUILT}, "errors": {}}

    written = rebuilt_folder(tmp_path, monkeypatch, [answer("Q01"), answer("Q02")], container)

    assert written["matched_every_record"] is True


ANOTHER_SCORE = {**REBUILT, "given": [{**REBUILT["given"][0], "score": 0.4}]}


@pytest.mark.parametrize(
    "container",
    [
        # A score of Q02 differs from its record; its rebuild failed; the container gave nothing for it.
        {"rebuilt": {"Q01#1": REBUILT, "Q02#1": ANOTHER_SCORE}, "errors": {}},
        {"rebuilt": {"Q01#1": REBUILT}, "errors": {"Q02#1": "RuntimeError: provider down"}},
        {"rebuilt": {"Q01#1": REBUILT}, "errors": {}},
    ],
)
def test_one_record_the_rebuild_does_not_match_or_did_not_reach_is_enough_for_the_run_folder_to_say_so(
    tmp_path, monkeypatch, container
):
    written = rebuilt_folder(tmp_path, monkeypatch, [answer("Q01"), answer("Q02")], container)

    assert written["matched_every_record"] is False


def test_an_answer_the_wiki_did_not_accept_has_no_record_to_match(tmp_path, monkeypatch):
    refused = answer("Q02", accepted=False, end=None)
    container = {"rebuilt": {"Q01#1": REBUILT}, "errors": {}}

    written = rebuilt_folder(tmp_path, monkeypatch, [answer("Q01"), refused], container)

    assert written["matched_every_record"] is True


def test_a_run_with_no_record_to_match_is_not_written_as_matched(tmp_path, monkeypatch, capsys):
    refused = [answer("Q01", accepted=False, end=None), answer("Q02", accepted=False, end=None)]

    written = rebuilt_folder(tmp_path, monkeypatch, refused, {"rebuilt": {}, "errors": {}})

    assert (written["matched_every_record"], written["records"], written["records_matched"]) == (False, 0, 0)
    assert "The rebuild matched 0 of 0 records: no record to match." in capsys.readouterr().out


@pytest.mark.parametrize(
    ("container", "said"),
    [
        ({"rebuilt": {"Q01#1": REBUILT, "Q02#1": REBUILT}, "errors": {}}, "matched 2 of 2 records: every record."),
        ({"rebuilt": {"Q01#1": REBUILT, "Q02#1": ANOTHER_SCORE}, "errors": {}}, "matched 1 of 2 records: not every"),
    ],
)
def test_the_command_says_how_many_records_the_rebuild_matched_and_the_folder_keeps_the_counts(
    tmp_path, monkeypatch, capsys, container, said
):
    written = rebuilt_folder(tmp_path, monkeypatch, [answer("Q01"), answer("Q02")], container)

    assert said in capsys.readouterr().out
    assert (written["records"], written["records_matched"]) == (2, int(said.split()[1]))
