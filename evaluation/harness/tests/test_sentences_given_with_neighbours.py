"""The sentences given with their neighbours, rebuilt and checked against the question record (spec: complex
questions, "Candidate 4: more of the documentation for the answering model", "One place that knows what the answering
model is given"): the commands `sentences-given` and `quotes` through the harness's entry point, on an invented ask
run folder and with an invented API container.

The container is a command that reads the harness's script on its standard input and runs it over invented modules of
the wiki. Its one module of what the answering model is given notes what it was asked with and gives what the test
says it gives: before any cut, and after the cut of the prompt's limit that so many sentences survived."""

import json
import sys
import uuid
from pathlib import Path

import pytest

from evaluation.harness.__main__ import main

HUB, ASKER, SESSION = (str(uuid.UUID(int=n)) for n in (1, 2, 3))
KEY = "C01#1"

PASSPORT = "Bring your passport."
CONTRACT = "Sign the contract on day one."
BADGE = "Collect your badge at reception."
LUNCH = "Lunch is served at noon."
SIX_WEEKS = "The course takes six weeks."
REVIEW = "It ends with a review."
LEAD = "Ask your lead about the next steps."
GYM = "The gym opens at seven."
# The passages found: the first two give sentences, the third none.
FOUND = [
    {"passage_id": "p1", "text": f"{PASSPORT} {CONTRACT} {BADGE} {LUNCH}"},
    {"passage_id": "p2", "text": f"{SIX_WEEKS} {REVIEW} {LEAD}"},
    {"passage_id": "p3", "text": "The VPN client is installed by IT."},
]


def sentence(text: str, passage: str, score: float, given_as: str) -> dict:
    return {"text": text, "passage_id": passage, "score": score, "given_as": given_as}


# What the one module gives with two sentences chosen and one neighbour to each side: in the order of reading, the page
# of the best sentence first, so that the quote numbers do not follow the scores.
GIVEN = [
    sentence(PASSPORT, "p1", 0.1, "neighbour"),
    sentence(CONTRACT, "p1", 0.9, "chosen"),
    sentence(BADGE, "p1", 0.3, "neighbour"),
    sentence(SIX_WEEKS, "p2", 0.2, "neighbour"),
    sentence(REVIEW, "p2", 0.6, "chosen"),
    sentence(LEAD, "p2", 0.05, "neighbour"),
]
# And once the prompt's limit dropped the worse chosen sentence with its neighbours.
AFTER_THE_CUT = GIVEN[:3]
# The same two chosen with no neighbours, as before sentences were given with them.
CHOSEN_ALONE = [GIVEN[1], GIVEN[4]]

# What a run folder says was in force for its run, as `ask --in-force` keeps it; before the candidate the assistant's
# settings held no neighbours.
WITH_NEIGHBOURS = """
[wiki_wide_settings.assistant]
chat_exchanges_sent = 3
sentences_given = 2
neighbours_each_side = 1

[wiki_wide_settings.indexing]
passage_size_tokens = 500
passage_overlap_tokens = 50
"""
BEFORE_THE_CANDIDATE = WITH_NEIGHBOURS.replace("neighbours_each_side = 1\n", "")
# What the installation holds when the rebuild is made: other numbers than those of the run.
IN_FORCE_AT_THE_REBUILD = {
    "assistant": {"sentences_given": 7, "neighbours_each_side": 3},
    "indexing": {"passage_overlap_tokens": 40},
}

QUESTIONS = f"""
[[questions]]
id = "C01"
hub = "H1"
covered = true
source = "P1-01"
question = "What do I do on my first day?"
key_elements = ["the contract", "the badge", "lunch", "the gym", "the passport", "the review"]
evidence = ["contract", "badge", "noon", "seven", "passport", "review"]
expected_quotes = [[{json.dumps(CONTRACT)}], [{json.dumps(BADGE)}], [{json.dumps(LUNCH)}], [{json.dumps(GYM)}],
                   [{json.dumps(PASSPORT)}], [{json.dumps(REVIEW)}]]
needs_attention = []
"""

CONTAINER = r'''
"""An invented API container: Python given a script on its standard input, the wiki's modules invented."""
import json
import sys
import types
from pathlib import Path

HERE = Path(__file__).parent
SAYS = json.loads((HERE / "says.json").read_text(encoding="utf-8"))


class Numbers:
    def __init__(self, sentences_given, neighbours_each_side, passage_overlap):
        self.sentences_given = sentences_given
        self.neighbours_each_side = neighbours_each_side
        self.passage_overlap = passage_overlap

    @classmethod
    def of(cls, assistant, indexing):
        (HERE / "numbers_of.json").write_text(json.dumps({"assistant": assistant, "indexing": indexing}))
        return cls(assistant["sentences_given"], assistant["neighbours_each_side"], indexing["passage_overlap_tokens"])


async def given_for(index, reranking, *, question, earlier_questions, hub, asker, chat_session, numbers, surviving):
    asked = {"question": question, "hub": str(hub), "asker": str(asker), "chat_session": str(chat_session),
             "numbers": vars(numbers), "surviving": surviving}
    with (HERE / "asked.jsonl").open("a", encoding="utf-8") as noted:
        noted.write(json.dumps(asked) + "\n")
    found = {p["passage_id"]: types.SimpleNamespace(id=p["passage_id"], text=p["text"]) for p in SAYS["found"]}
    given = SAYS["given"] if surviving is None else SAYS["within"][str(surviving)]
    sentences = [
        types.SimpleNamespace(number=n, text=s["text"], passage=found[s["passage_id"]], score=s["score"],
                              given_as=s["given_as"])
        for n, s in enumerate(given, 1)
    ]
    return types.SimpleNamespace(found=list(found.values()), sentences=sentences)


class Giver:
    def __init__(self, *args, **kwargs):
        pass

    async def refresh(self):
        pass

    def reranking_model(self):
        return types.SimpleNamespace(model=object(), name="bge-reranker")


class Session:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, statement):
        return types.SimpleNamespace(scalar=lambda: "wiki_api")


def in_force(group):
    async def get(session):
        return SAYS["in_force"][group]

    return types.SimpleNamespace(get=get)


sys.modules |= {
    "sqlalchemy": types.SimpleNamespace(text=lambda sql: sql),
    "course_work.config": types.SimpleNamespace(
        get_settings=lambda: types.SimpleNamespace(required_data_keys=lambda: None)
    ),
    "course_work.database": types.SimpleNamespace(AsyncSessionLocal=Session),
    "course_work.services.ai.model_giver": types.SimpleNamespace(ModelGiver=Giver),
    "course_work.services.search_index": types.SimpleNamespace(
        DoclingExtractor=lambda: None, SearchIndex=lambda **given: None
    ),
    "course_work.services.rag.given": types.SimpleNamespace(Numbers=Numbers, given_for=given_for),
    "course_work.services.assistant_settings": types.SimpleNamespace(ASSISTANT=in_force("assistant")),
    "course_work.services.indexing_settings": types.SimpleNamespace(INDEXING_SETTINGS=in_force("indexing")),
    "course_work.services.storage": types.SimpleNamespace(get_storage_service=lambda: None),
    "course_work.settings_for_tests": types.SimpleNamespace(settings_for_tests=lambda settings: None),
}
exec(compile(sys.stdin.read(), "the harness's script", "exec"), {"__name__": "__main__"})
'''


def answer(**more) -> dict:
    """An answer of an ask run with its question record, as answers.jsonl keeps it: asked with two sentences chosen
    and one neighbour to each side, nothing cut. It names the chosen contract in a verified sentence and the
    passport, a neighbour, in a sentence the checking model removed."""
    contract = {"number": 2, "content": CONTRACT, "title": "First day"}
    passport = {"number": 1, "content": PASSPORT, "title": "First day"}
    line = {
        "id": "C01", "table": "questions", "repetition": 1, "asker": "newcomer", "hub": "H1",
        "question": "What do I do on my first day?", "session_id": SESSION, "accepted": True, "outcome": "answered",
        "parts": [
            {"kind": "verified", "text": "Sign the contract [2].", "quote_numbers": [2], "quotes": [contract]},
            {"kind": "removed", "quotes": [passport]},
        ],
        "references": [contract, passport],
        "end": "answered", "reason": None, "model": "qwen3:8b", "reranking_model": "bge-reranker",
        "found": [{"passage_id": "p1"}, {"passage_id": "p2"}],
        "reranking_scores": [s["score"] for s in GIVEN], "given_as": [s["given_as"] for s in GIVEN],
        "removed": [{"text": "Bring it [1].", "quote_numbers": [1], "reason": "checking", "probability": 0.1}],
        "from_memory": False, "replayed": False, "record_missing": False,
    }
    return {**line, **more}


# The same answer once its prompt was cut at its limit: the record keeps what was left, numbered after the cut.
CUT = {
    "found": [{"passage_id": "p1"}],
    "reranking_scores": [s["score"] for s in AFTER_THE_CUT],
    "given_as": [s["given_as"] for s in AFTER_THE_CUT],
}
# The same question answered before sentences were given with their neighbours: the record keeps no marks.
BEFORE = {
    "parts": [{"kind": "verified", "text": "Sign the contract [1].", "quote_numbers": [1],
               "quotes": [{"number": 1, "content": CONTRACT, "title": "First day"}]}],
    "references": [{"number": 1, "content": CONTRACT, "title": "First day"}],
    "reranking_scores": [0.9, 0.6],
    "given_as": None,
    "removed": [],
}


def ask_run(tmp_path, line: dict, in_force: str = WITH_NEIGHBOURS) -> Path:
    """The folder of an ask run of one answer, `line`, whose run.toml says what was `in_force` for the run."""
    load = tmp_path / "load"
    load.mkdir()
    identifiers = {"hubs": {"H1": HUB}, "accounts": {"newcomer": ASKER}}
    (load / "identifiers.json").write_text(json.dumps(identifiers), encoding="utf-8")
    questions = tmp_path / "questions.toml"
    questions.write_text(QUESTIONS, encoding="utf-8")
    folder = tmp_path / "asked"
    folder.mkdir()
    (folder / "run.toml").write_text(
        f'run = "C4local"\nload = {json.dumps(str(load))}\nquestions = {json.dumps(str(questions))}\n'
        f'model = "default"\n{in_force}',
        encoding="utf-8",
    )
    (folder / "answers.jsonl").write_text(json.dumps(line) + "\n", encoding="utf-8")
    return folder


def container(tmp_path, given: list[dict] = GIVEN, **within: list[dict]) -> str:
    """The command of an invented API container whose module gives `given` before any cut and when as many survive,
    and, told that another number of sentences survived the prompt's limit, what `within` says for that number."""
    folder = tmp_path / "container"
    folder.mkdir()
    after = {str(len(given)): given} | {number.removeprefix("surviving_"): left for number, left in within.items()}
    says = {"found": FOUND, "given": given, "within": after, "in_force": IN_FORCE_AT_THE_REBUILD}
    (folder / "says.json").write_text(json.dumps(says), encoding="utf-8")
    (folder / "container.py").write_text(CONTAINER, encoding="utf-8")
    return f'"{sys.executable}" "{folder / "container.py"}"'


def asked_of_the_module(tmp_path) -> list[dict]:
    """What the container's one module was asked, in order."""
    noted = tmp_path / "container" / "asked.jsonl"
    return [json.loads(line) for line in noted.read_text(encoding="utf-8").splitlines()]


def handed_to_the_numbers(tmp_path) -> dict:
    """The groups of wiki-wide settings the container's module made its numbers of."""
    return json.loads((tmp_path / "container" / "numbers_of.json").read_text(encoding="utf-8"))


def rebuilt(folder: Path, api_python: str) -> dict:
    """What `sentences-given` writes into the run folder."""
    assert main(["sentences-given", "--folder", str(folder), "--api-python", api_python]) == 0
    return json.loads((folder / "sentences_given.json").read_text(encoding="utf-8"))


def stages(tmp_path, folder: Path) -> dict[str, str | None]:
    """Where each key element of the one question was lost, by the `quotes` command on the run folder."""
    assert main(["quotes", "--run", "C4local-quotes", "--asked", str(folder), "--runs", str(tmp_path / "runs")]) == 0
    [quotes] = (tmp_path / "runs").iterdir()
    [row] = [json.loads(line) for line in (quotes / "quotes.jsonl").read_text(encoding="utf-8").splitlines()]
    assert row["sentences_given"] == "rebuilt"
    names = ("contract", "badge", "lunch", "gym", "passport", "review")
    return dict(zip(names, (element["lost_in"] for element in row["elements"])))


def test_the_rebuild_asks_the_one_module_with_the_numbers_of_the_run_not_those_in_force_at_the_rebuild(tmp_path):
    folder = ask_run(tmp_path, answer())

    written = rebuilt(folder, container(tmp_path))

    numbers = {"sentences_given": 2, "neighbours_each_side": 1, "passage_overlap": 50}
    assert asked_of_the_module(tmp_path) == [
        {
            "question": "What do I do on my first day?", "hub": HUB, "asker": ASKER, "chat_session": SESSION,
            "numbers": {"sentences_given": 2, "neighbours_each_side": 1, "passage_overlap": 50},
            # As many as the record marks: nothing was cut.
            "surviving": 6,
        }
    ]
    assert (written["numbers"], written["numbers_of"]) == (numbers, "run")
    assert written["errors"] == {}


def test_with_neighbours_the_rebuild_matches_the_record_each_sentence_with_its_quote_number_score_and_mark(tmp_path):
    # The record's scores are the reranking model's as stored: a hair off those of the rebuild.
    scores = [score + 1e-7 for score in answer()["reranking_scores"]]
    folder = ask_run(tmp_path, answer(reranking_scores=scores))

    written = rebuilt(folder, container(tmp_path))

    assert written["answers"][KEY] == {
        "found": FOUND,
        "given": [
            {"number": 1, "text": PASSPORT, "passage_id": "p1", "score": 0.1, "given_as": "neighbour"},
            {"number": 2, "text": CONTRACT, "passage_id": "p1", "score": 0.9, "given_as": "chosen"},
            {"number": 3, "text": BADGE, "passage_id": "p1", "score": 0.3, "given_as": "neighbour"},
            {"number": 4, "text": SIX_WEEKS, "passage_id": "p2", "score": 0.2, "given_as": "neighbour"},
            {"number": 5, "text": REVIEW, "passage_id": "p2", "score": 0.6, "given_as": "chosen"},
            {"number": 6, "text": LEAD, "passage_id": "p2", "score": 0.05, "given_as": "neighbour"},
        ],
        # Every shown quote is the sentence of its quote number: 2 the chosen contract, 1 its neighbour.
        "mismatches": [],
    }
    assert (written["records"], written["records_matched"], written["matched_every_record"]) == (1, 1, True)


def test_the_rebuild_matches_a_record_whose_prompt_was_cut_at_its_limit_a_chosen_sentence_dropped_with_its_neighbours(
    tmp_path,
):
    folder = ask_run(tmp_path, answer(**CUT))

    written = rebuilt(folder, container(tmp_path, surviving_3=AFTER_THE_CUT))

    # The cut is the record's: the module is told how many sentences the record marks, and makes it again.
    assert [asked["surviving"] for asked in asked_of_the_module(tmp_path)] == [3]
    assert written["answers"][KEY]["mismatches"] == []
    assert [(g["number"], g["text"], g["given_as"]) for g in written["answers"][KEY]["given"]] == [
        (1, PASSPORT, "neighbour"),
        (2, CONTRACT, "chosen"),
        (3, BADGE, "neighbour"),
    ]
    assert written["matched_every_record"] is True


@pytest.mark.parametrize(
    "differs, mismatch",
    [
        # The record marks the badge as chosen, the rebuild gives it as a neighbour.
        ({"given_as": ["neighbour", "chosen", "chosen", "neighbour", "chosen", "neighbour"]}, "marks"),
        # The record keeps the scores in another order, as best first.
        ({"reranking_scores": [0.9, 0.6, 0.3, 0.2, 0.1, 0.05]}, "scores"),
        # The asker was shown another sentence as quote number 3 than the rebuild gives there.
        ({"references": [{"number": 3, "content": CONTRACT}]}, "quote 3"),
        # The record keeps a cut the module does not make again: it gives more sentences than the record marks.
        (CUT | {"given_as": ["neighbour", "chosen"], "reranking_scores": [0.1, 0.9]}, "scores"),
    ],
)
def test_a_rebuild_that_differs_from_the_record_is_written_beside_it_as_a_mismatch_not_hidden(
    tmp_path, capsys, differs, mismatch
):
    folder = ask_run(tmp_path, answer(**differs))

    written = rebuilt(folder, container(tmp_path, surviving_2=AFTER_THE_CUT))

    mismatches = written["answers"][KEY]["mismatches"]
    assert any(said.startswith(mismatch) for said in mismatches), mismatches
    # The rebuild is written all the same, beside what differs.
    assert written["answers"][KEY]["given"]
    assert (written["records_matched"], written["matched_every_record"]) == (0, False)
    assert "1 differ from their record" in capsys.readouterr().out


def test_an_expected_sentence_given_as_a_neighbour_counts_as_given_and_one_neither_chosen_nor_a_neighbour_as_not_given(
    tmp_path,
):
    folder = ask_run(tmp_path, answer())
    rebuilt(folder, container(tmp_path))

    assert stages(tmp_path, folder) == {
        "contract": None,
        # Given as a neighbour, with a quote number, and no sentence of the answer named it.
        "badge": "not_shown",
        # A sentence of a passage found, next to no chosen sentence.
        "lunch": "not_given",
        "gym": "not_in_found",
        # A neighbour that was shown, while the one sentence naming it was removed.
        "passport": "sentence_removed",
        "review": "not_shown",
    }


def test_an_expected_sentence_the_cut_of_the_prompts_limit_dropped_was_lost_as_not_given(tmp_path):
    folder = ask_run(tmp_path, answer(**CUT))
    rebuilt(folder, container(tmp_path, surviving_3=AFTER_THE_CUT))

    lost = stages(tmp_path, folder)

    # Chosen before the cut, and a sentence of a passage found still.
    assert lost["review"] == "not_given"
    assert (lost["contract"], lost["badge"], lost["lunch"], lost["gym"], lost["passport"]) == (
        None, "not_shown", "not_given", "not_in_found", "sentence_removed",
    )


def test_a_run_folder_of_before_the_candidate_is_rebuilt_with_no_neighbours_and_its_record_without_marks_as_before(
    tmp_path,
):
    folder = ask_run(tmp_path, answer(**BEFORE), in_force=BEFORE_THE_CANDIDATE)

    written = rebuilt(folder, container(tmp_path, given=CHOSEN_ALONE))

    # The run's folder names no neighbours: its sentences were given with none, whatever is in force now.
    [asked] = asked_of_the_module(tmp_path)
    assert asked["numbers"] == {"sentences_given": 2, "neighbours_each_side": 0, "passage_overlap": 50}
    # As many survived as the record keeps scores.
    assert asked["surviving"] == 2
    assert written["answers"][KEY]["mismatches"] == []
    assert [(g["text"], g["passage_id"], g["score"]) for g in written["answers"][KEY]["given"]] == [
        (CONTRACT, "p1", 0.9),
        (REVIEW, "p2", 0.6),
    ]
    assert written["matched_every_record"] is True
    assert stages(tmp_path, folder) == {
        "contract": None, "badge": "not_given", "lunch": "not_given", "gym": "not_in_found", "passport": "not_given",
        "review": "not_shown",
    }


def test_a_run_folder_that_says_nothing_of_what_was_in_force_is_rebuilt_with_the_numbers_in_force_at_the_rebuild(
    tmp_path,
):
    folder = ask_run(tmp_path, answer(), in_force="")

    written = rebuilt(folder, container(tmp_path))

    [asked] = asked_of_the_module(tmp_path)
    assert asked["numbers"] == {"sentences_given": 7, "neighbours_each_side": 3, "passage_overlap": 40}
    assert (written["numbers"], written["numbers_of"]) == (asked["numbers"], "installation")


def test_the_module_makes_its_numbers_of_the_groups_of_wiki_wide_settings_whole_as_the_run_folder_keeps_them(tmp_path):
    # A number a later candidate adds to a group reaches the module with no change in the harness.
    later = WITH_NEIGHBOURS.replace("sentences_given = 2\n", "sentences_given = 2\nlater_number = 4\n")
    folder = ask_run(tmp_path, answer(), in_force=later)

    rebuilt(folder, container(tmp_path))

    assert handed_to_the_numbers(tmp_path) == {
        "assistant": {"chat_exchanges_sent": 3, "sentences_given": 2, "later_number": 4, "neighbours_each_side": 1},
        "indexing": {"passage_size_tokens": 500, "passage_overlap_tokens": 50},
    }


def test_a_run_folder_that_names_no_neighbours_hands_the_module_its_groups_whole_with_none(tmp_path):
    folder = ask_run(tmp_path, answer(**BEFORE), in_force=BEFORE_THE_CANDIDATE)

    rebuilt(folder, container(tmp_path, given=CHOSEN_ALONE))

    assert handed_to_the_numbers(tmp_path)["assistant"] == {
        "chat_exchanges_sent": 3, "sentences_given": 2, "neighbours_each_side": 0,
    }


def test_a_run_with_no_question_record_asks_the_module_nothing_and_names_no_numbers(tmp_path):
    folder = ask_run(tmp_path, answer(accepted=False))

    written = rebuilt(folder, container(tmp_path))

    assert (written["numbers"], written["numbers_of"], written["records"]) == (None, None, 0)


def test_a_record_with_marks_whose_answering_model_was_not_asked_is_rebuilt_uncut_and_gives_nothing(tmp_path):
    not_asked = dict(model=None, end="not_found", reason="unrelated", parts=[], references=[], removed=[], found=FOUND)
    folder = ask_run(tmp_path, answer(**not_asked))

    written = rebuilt(folder, container(tmp_path))

    # No prompt was made, so nothing was cut: the module is told of no cut.
    assert [asked["surviving"] for asked in asked_of_the_module(tmp_path)] == [None]
    assert (written["answers"][KEY]["mismatches"], written["answers"][KEY]["given"]) == ([], [])
    assert written["matched_every_record"] is True


def test_a_record_with_marks_whose_answering_model_was_not_asked_differs_where_its_marks_are_not_the_uncut_rebuilds(
    tmp_path,
):
    not_asked = dict(model=None, end="not_found", reason="unrelated", parts=[], references=[], removed=[], found=FOUND)
    marks = ["chosen"] * 6
    folder = ask_run(tmp_path, answer(**not_asked, given_as=marks))

    written = rebuilt(folder, container(tmp_path))

    [mismatch] = written["answers"][KEY]["mismatches"]
    assert mismatch.startswith("marks: the record keeps ['chosen'")


def test_a_run_folder_of_before_the_candidate_rebuilt_anew_by_the_candidates_wiki_differs_from_its_records(tmp_path):
    # Its record keeps the scores best first and no marks, the asker shown the best as quote 1; the candidate's module
    # numbers in the order of reading even with no neighbours. Only the rebuild made by the wiki of its run matches it.
    shown = {"number": 1, "content": REVIEW, "title": "Course"}
    record = BEFORE | {"parts": [], "references": [shown], "reranking_scores": [0.6, 0.3]}
    folder = ask_run(tmp_path, answer(**record), in_force=BEFORE_THE_CANDIDATE)
    in_the_order_of_reading = [sentence(BADGE, "p1", 0.3, "chosen"), sentence(REVIEW, "p2", 0.6, "chosen")]

    written = rebuilt(folder, container(tmp_path, given=in_the_order_of_reading))

    assert written["answers"][KEY]["mismatches"] == [
        "scores: the record keeps [0.6, 0.3], the rebuild gave [0.3, 0.6]",
        f"quote 1: shown {REVIEW!r}, the rebuild gave {BADGE!r}",
    ]
    assert (written["records_matched"], written["matched_every_record"]) == (0, False)
