"""The texts of the passages given to the model, on invented answers and an invented output of the API container."""

import json

import pytest

from evaluation.harness.passages import MARK, PassagesFailed, contexts_of, read_output, requests_of, script

IDENTIFIERS = {"accounts": {"newcomer": "u-1"}, "hubs": {"H1": "h-1"}}


def answer(id, repetition=1, accepted=True, found=("p1", "p2")):
    return {
        "id": id,
        "repetition": repetition,
        "asker": "newcomer",
        "hub": "H1",
        "session_id": f"s-{id}-{repetition}",
        "accepted": accepted,
        "found": None if found is None else [{"passage_id": p} for p in found],
    }


def test_one_reading_for_each_accepted_answer_with_passages_under_its_asker_and_its_chat_session():
    answers = [answer("Q01"), answer("Q02", accepted=False, found=None), answer("U01", found=())]
    assert requests_of(answers, IDENTIFIERS) == [
        {"key": "Q01#1", "asker_id": "u-1", "session_id": "s-Q01-1", "passage_ids": ["p1", "p2"]}
    ]


def test_the_script_reads_as_the_asker_in_the_chat_session_and_is_python():
    text = script([{"key": "Q01#1", "asker_id": "u-1", "session_id": "s", "passage_ids": ["p1"]}])
    compile(text, "script", "exec")
    assert "act_for" in text and "asking_in" in text and "Q01#1" in text


def test_the_output_gives_the_database_account_and_each_answers_texts_by_passage():
    output = "a log line\n" + MARK + json.dumps(
        {"database_account": "wiki_api", "readings": [{"key": "Q01#1", "texts": {"p1": "One."}}]}
    )
    found = read_output(output)
    assert found["database_account"] == "wiki_api"
    assert found["texts"] == {"Q01#1": {"p1": "One."}}


def test_no_result_in_the_output_fails():
    with pytest.raises(PassagesFailed):
        read_output("Traceback ...")


def test_the_contexts_of_an_answer_are_its_passages_texts_in_order_and_an_id_not_read_is_listed_never_guessed():
    texts = {"Q01#1": {"p2": "Two.", "p1": "One."}, "Q02#1": {"p1": "One."}}
    assert contexts_of(answer("Q01"), texts) == (["One.", "Two."], [])
    assert contexts_of(answer("Q02"), texts) == (["One."], ["p2"])
