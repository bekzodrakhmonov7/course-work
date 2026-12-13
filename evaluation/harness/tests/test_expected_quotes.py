"""The expected quotes of the answerable questions (spec, "Expected-quote builder and check"): the sentences of the
current version of every page and attachment a question names, cut as the wiki cuts them, that hold a key element's
evidence. Through the command, with psql in the database container replaced by a fake."""

import argparse
import json
import tomllib

from evaluation.harness.expected_quotes import propose, run_command

PAGE, PAGE_VERSION, ATTACHMENT, ATTACHMENT_PAGE, HANDBOOK, HANDBOOK_PAGE = (
    f"00000000-0000-0000-0000-00000000000{n}" for n in range(1, 7)
)
IDENTIFIERS = {
    "items": {
        "P1-03": {"hub": "H1", "kind": "page", "page_id": PAGE, "versions": {"1": PAGE_VERSION}},
        "A3-01": {"hub": "H3", "kind": "attachment", "attachment_id": ATTACHMENT, "page_id": ATTACHMENT_PAGE},
        "A1-02": {"hub": "H1", "kind": "attachment", "attachment_id": HANDBOOK, "page_id": HANDBOOK_PAGE},
    }
}
QUESTIONS = """
[[questions]]
id = "Q01"
covered = true
source = "P1-03"
key_elements = ["after 6 weeks in the team", "after the course Production basics"]
evidence = ["only after 6 weeks in the team", "the team. Finish"]

[[questions]]
id = "Q30"
covered = true
source = "A3-01"
key_elements = ["15 years"]
evidence = ["Lifetime = 15 years"]

[[questions]]
id = "U01"
covered = false
"""
STORED = {
    "P1-03": ["You get read access only after 6 weeks in the team. Finish Production basics.", "Ask Ana."],
    "A3-01": ["Meters are below. KV-340, Lifetime = 15 years. KV-340, Battery = lithium."],
}


class FakePsql:
    """psql in the database container: it answers the query with the stored passages of each source asked for."""

    def __init__(self, stored=STORED):
        self.stored, self.queries = stored, []

    def __call__(self, statement: str, psql: str) -> str:
        self.queries.append(statement)
        asked = [item for item in self.stored if item in statement]
        return json.dumps([{"item": item, "texts": self.stored[item]} for item in asked], indent=1) + "\n"


def command(tmp_path, *, check=False, questions=QUESTIONS, psql=None, in_force=None):
    (tmp_path / "load").mkdir(exist_ok=True)
    (tmp_path / "load" / "identifiers.json").write_text(json.dumps(IDENTIFIERS), encoding="utf-8")
    (tmp_path / "questions.toml").write_text(questions, encoding="utf-8")
    args = argparse.Namespace(
        load=str(tmp_path / "load"),
        questions=str(tmp_path / "questions.toml"),
        out=str(tmp_path / "proposal"),
        check=check,
        psql="psql -c",
        # As a caller that knows nothing of the file of what is in force has it: without the option.
        **({"in_force": str(in_force)} if in_force else {}),
    )
    return run_command(args, run=psql or FakePsql())


def test_the_command_reads_the_current_passages_of_each_source_and_only_reads(tmp_path):
    psql = FakePsql()

    command(tmp_path, psql=psql)

    (query,) = psql.queries
    assert all(word not in query.upper() for word in ("INSERT", "UPDATE", "DELETE", "TRUNCATE", "ALTER", "DROP"))
    assert PAGE in query and ATTACHMENT in query and "current_version_id" in query


def test_the_command_writes_a_proposal_and_the_needs_attention_list_and_leaves_the_question_file(tmp_path):
    assert command(tmp_path) == 0

    proposal = tomllib.loads((tmp_path / "proposal" / "expected_quotes.toml").read_text(encoding="utf-8"))
    assert proposal["questions"] == [
        {
            "id": "Q01",
            "source": "P1-03",
            "expected_quotes": [["You get read access only after 6 weeks in the team."], []],
            "needs_attention": [{"element": 1, "reason": "crosses_sentences"}],
        },
        {
            "id": "Q30",
            "source": "A3-01",
            "expected_quotes": [["KV-340, Lifetime = 15 years. KV-340, Battery = lithium."]],
            "needs_attention": [],
        },
    ]
    listed = (tmp_path / "proposal" / "needs_attention.txt").read_text(encoding="utf-8")
    assert "Q01" in listed and "crosses_sentences" in listed and "the team. Finish" in listed
    assert "Q30" not in listed
    assert (tmp_path / "questions.toml").read_text(encoding="utf-8") == QUESTIONS


APPROVED = """
[[questions]]
id = "Q01"
covered = true
source = "P1-03"
key_elements = ["after 6 weeks in the team", "after the course Production basics"]
evidence = ["only after 6 weeks in the team", "Production basics"]
expected_quotes = [["You get read access only after 6 weeks in the team."], ["Finish Production basics.", "Ask Ana"]]

[[questions]]
id = "Q30"
covered = true
source = "A3-01"
key_elements = ["15 years"]
evidence = ["Lifetime = 15 years"]
expected_quotes = [["KV-340, Lifetime  = 15 years."]]
"""


def test_the_check_refuses_a_key_element_none_of_whose_expected_quotes_is_a_current_sentence(tmp_path, capsys):
    assert command(tmp_path, check=True, questions=APPROVED) == 1

    printed = capsys.readouterr()
    assert printed.err.splitlines() == [
        "Q30: none of the expected quotes of key element 1 ('15 years') is a sentence of the current version of "
        "A3-01: 'KV-340, Lifetime  = 15 years.'"
    ]
    assert not (tmp_path / "proposal").exists()


def test_the_check_notes_an_expected_quote_that_is_no_sentence_while_another_of_its_element_is_one(tmp_path, capsys):
    approved = APPROVED.replace(
        "KV-340, Lifetime  = 15 years.", "KV-340, Lifetime = 15 years. KV-340, Battery = lithium."
    )

    assert command(tmp_path, check=True, questions=approved) == 0

    printed = capsys.readouterr()
    assert printed.err == ""
    assert "Noted: Q01: 'Ask Ana' is no sentence of the current version of P1-03" in printed.out
    assert "You get read access" not in printed.out and "Finish Production basics." not in printed.out


UNSETTLED = """
[[questions]]
id = "Q01"
covered = true
source = "P1-03"
key_elements = ["after 6 weeks in the team", "after the course Production basics"]
evidence = ["only after 6 weeks in the team", "the team. Finish"]
expected_quotes = [["You get read access only after 6 weeks in the team."], []]
needs_attention = [{element = 1, reason = "crosses_sentences"}]
"""


def test_the_check_refuses_a_key_element_left_without_an_expected_quote(tmp_path, capsys):
    assert command(tmp_path, check=True, questions=UNSETTLED) == 1

    assert capsys.readouterr().err.splitlines() == [
        "Q01: key element 2 ('after the course Production basics') has no expected quote"
    ]


SEVERAL = """
[[questions]]
id = "C01"
covered = true
category = "several_pages"
sources = ["P1-03", "A1-02"]
key_elements = ["by the break-glass procedure", "two engineers approve", "for 4 hours", "the request is logged"]
evidence = ["break-glass", "Two engineers approve", "after 4 hours", "is logged"]

[[questions]]
id = "G02"
covered = false
guarding_kind = "follow_up_not_answered"
kind = "absent"
"""
STORED_SEVERAL = {
    "P1-03": ["Write access to production is given only by the break-glass procedure. Ask Ana."],
    "A1-02": [
        "Open a break-glass request. Two engineers approve it.",
        "Two engineers approve it. Access ends after 4 hours.",
    ],
}
BY_THE_PROCEDURE = "Write access to production is given only by the break-glass procedure."


def test_expected_quotes_are_proposed_from_every_page_and_attachment_a_question_names(tmp_path):
    psql = FakePsql(STORED_SEVERAL)

    assert command(tmp_path, questions=SEVERAL, psql=psql) == 0

    (query,) = psql.queries
    assert PAGE in query and HANDBOOK in query and "current_version_id" in query
    proposal = tomllib.loads((tmp_path / "proposal" / "expected_quotes.toml").read_text(encoding="utf-8"))
    assert proposal["questions"] == [
        {
            "id": "C01",
            "sources": ["P1-03", "A1-02"],
            "expected_quotes": [
                [BY_THE_PROCEDURE, "Open a break-glass request."],
                ["Two engineers approve it."],
                ["Access ends after 4 hours."],
                [],
            ],
            "needs_attention": [{"element": 3, "reason": "evidence_not_found"}],
        }
    ]
    assert (tmp_path / "proposal" / "needs_attention.txt").read_text(encoding="utf-8").splitlines() == [
        "C01 (P1-03, A1-02) key element 4 'the request is logged': evidence_not_found; evidence ['is logged']"
    ]
    assert (tmp_path / "questions.toml").read_text(encoding="utf-8") == SEVERAL


def test_the_check_refuses_every_key_element_of_an_answerable_question_without_expected_quotes(tmp_path, capsys):
    assert command(tmp_path, check=True, questions=SEVERAL, psql=FakePsql(STORED_SEVERAL)) == 1

    printed = capsys.readouterr()
    assert printed.err.splitlines() == [
        "C01: key element 1 ('by the break-glass procedure') has no expected quote",
        "C01: key element 2 ('two engineers approve') has no expected quote",
        "C01: key element 3 ('for 4 hours') has no expected quote",
        "C01: key element 4 ('the request is logged') has no expected quote",
    ]
    assert printed.out == ""


APPROVED_SEVERAL = SEVERAL.replace(
    'evidence = ["break-glass", "Two engineers approve", "after 4 hours", "is logged"]',
    """evidence = ["break-glass", "Two engineers approve", "after 4 hours", "is logged"]
expected_quotes = [
    ["Write access to production is given only by the break-glass procedure.", "Open a break-glass request."],
    ["Two engineers approve it.", "Two engineers approve the request."],
    ["Access ends after 4 hours."],
    ["Every request is logged."],
]""",
)


def test_the_check_passes_expected_quotes_that_are_sentences_of_any_page_or_attachment_the_question_names(
    tmp_path, capsys
):
    stored = {**STORED_SEVERAL, "P1-03": STORED_SEVERAL["P1-03"] + ["Every request is logged."]}

    assert command(tmp_path, check=True, questions=APPROVED_SEVERAL, psql=FakePsql(stored)) == 0

    printed = capsys.readouterr()
    assert printed.err == ""
    assert [line for line in printed.out.splitlines() if line.startswith("Noted: ")] == [
        "Noted: C01: 'Two engineers approve the request.' is no sentence of the current version of P1-03 or A1-02"
    ]


def test_the_check_refuses_an_element_whose_expected_quotes_are_sentences_of_none_of_them(tmp_path, capsys):
    assert command(tmp_path, check=True, questions=APPROVED_SEVERAL, psql=FakePsql(STORED_SEVERAL)) == 1

    assert capsys.readouterr().err.splitlines() == [
        "C01: none of the expected quotes of key element 4 ('the request is logged') is a sentence of the current "
        "version of P1-03 or A1-02: 'Every request is logged.'"
    ]


def test_the_check_passes_an_approved_file_whose_quotes_are_all_current_sentences(tmp_path):
    approved = APPROVED.replace(', "Ask Ana"', "").replace(
        "KV-340, Lifetime  = 15 years.", "KV-340, Lifetime = 15 years. KV-340, Battery = lithium."
    )

    assert command(tmp_path, check=True, questions=approved) == 0


def test_the_check_refuses_a_file_whose_expected_quotes_are_of_the_wrong_shape(tmp_path, capsys):
    wrong = APPROVED.replace('expected_quotes = [["KV-340, Lifetime  = 15 years."]]', "expected_quotes = []")

    assert command(tmp_path, check=True, questions=wrong) == 1
    assert "Q30: 0 expected_quotes entries for 1 key elements" in capsys.readouterr().err


# The result of the check, for the run folder -------------------------------------------------------------------------


def told(tmp_path, questions: str) -> tuple[int, dict]:
    """The check of `questions` given the file `settings --out` wrote for a run: its exit code, and what the file
    says afterwards."""
    file = tmp_path / "in_force.json"
    file.write_text(json.dumps({"limits": {"relevance": {"limit": 0.31}}}), encoding="utf-8")

    code = command(tmp_path, check=True, questions=questions, in_force=file)

    return code, json.loads(file.read_text(encoding="utf-8"))


def test_the_check_tells_the_file_of_what_is_in_force_that_it_passed_and_what_it_noted(tmp_path):
    approved = APPROVED.replace(
        "KV-340, Lifetime  = 15 years.", "KV-340, Lifetime = 15 years. KV-340, Battery = lithium."
    )

    code, written = told(tmp_path, approved)

    assert code == 0
    (check,) = written["expected_quotes_checks"]
    assert set(check) == {"checked_at", "questions", "passed", "refused", "noted"}
    assert (check["passed"], check["refused"]) == (True, [])
    assert check["noted"] == ["Q01: 'Ask Ana' is no sentence of the current version of P1-03"]
    assert check["questions"] == str((tmp_path / "questions.toml").resolve())
    # The file says all it said before.
    assert written["limits"] == {"relevance": {"limit": 0.31}}


def test_the_check_tells_the_file_every_key_element_it_refused(tmp_path):
    code, written = told(tmp_path, APPROVED)

    assert code == 1
    (check,) = written["expected_quotes_checks"]
    assert check["passed"] is False
    assert check["refused"] == [
        "Q30: none of the expected quotes of key element 1 ('15 years') is a sentence of the current version of "
        "A3-01: 'KV-340, Lifetime  = 15 years.'"
    ]


def test_the_check_tells_the_file_of_expected_quotes_of_the_wrong_shape_as_refused(tmp_path):
    wrong = APPROVED.replace('expected_quotes = [["KV-340, Lifetime  = 15 years."]]', "expected_quotes = []")

    code, written = told(tmp_path, wrong)

    assert code == 1
    (check,) = written["expected_quotes_checks"]
    assert (check["passed"], check["refused"]) == (False, ["Q30: 0 expected_quotes entries for 1 key elements"])


def test_evidence_in_one_sentence_makes_that_sentence_the_expected_quote():
    passages = ["Welcome to the team. Read access to production is given only after 6 weeks in the team. Ask Ana."]

    assert propose(passages, ["only after 6 weeks in the team"], elements=1) == {
        "expected_quotes": [["Read access to production is given only after 6 weeks in the team."]],
        "needs_attention": [],
    }


def test_every_sentence_holding_the_evidence_is_an_expected_quote_and_a_sentence_of_two_passages_counts_once():
    passages = [
        "Merging needs two approvals. One must come from a code owner.",
        "One must come from a code owner. Without two approvals the button stays grey.",
    ]

    assert propose(passages, ["two approvals", "code owner"], elements=2)["expected_quotes"] == [
        ["Merging needs two approvals.", "Without two approvals the button stays grey."],
        ["One must come from a code owner."],
    ]


def test_evidence_only_across_two_sentences_is_left_to_the_author():
    passages = ["The token expires after 4 hours. It cannot be extended."]

    assert propose(passages, ["4 hours. It cannot"], elements=1) == {
        "expected_quotes": [[]],
        "needs_attention": [{"element": 0, "reason": "crosses_sentences", "evidence": ["4 hours. It cannot"]}],
    }


def test_evidence_in_no_sentence_is_left_to_the_author_and_never_guessed():
    passages = ["The token expires after 4 hours."]

    assert propose(passages, ["expires after 4 hours", "<td>15 years</td>"], elements=2) == {
        "expected_quotes": [["The token expires after 4 hours."], []],
        "needs_attention": [{"element": 1, "reason": "evidence_not_found", "evidence": ["<td>15 years</td>"]}],
    }


def test_the_evidence_is_matched_with_its_spaces_normalised_and_its_case_kept():
    passages = ["Releases go out every second \tWednesday, in even  calendar weeks."]

    assert propose(passages, ["every second Wednesday,  in even calendar weeks"], elements=1)["expected_quotes"] == [
        ["Releases go out every second \tWednesday, in even  calendar weeks."]
    ]
    assert propose(passages, ["Every second Wednesday"], elements=1)["needs_attention"][0]["reason"] == (
        "evidence_not_found"
    )


def test_a_docling_table_row_is_one_expected_quote_with_its_headers():
    passages = [
        "Response times are below. P1, Response = 30 minutes. P1, Resolution = 4 hours. "
        "P2, Response = 2 hours. P2, Resolution = 1 day."
    ]

    assert propose(passages, ["Response = 2 hours"], elements=1)["expected_quotes"] == [
        ["P2, Response = 2 hours. P2, Resolution = 1 day."]
    ]


def test_a_lithuanian_sentence_is_cut_as_the_wiki_cuts_it():
    passages = ["Biuras atidaromas 9 val. ryte. Atostogų prašymą pateikite per savitarnos portalą."]

    assert propose(passages, ["per savitarnos portalą"], elements=1)["expected_quotes"] == [
        ["Atostogų prašymą pateikite per savitarnos portalą."]
    ]


def test_evidence_not_one_string_per_key_element_is_left_to_the_author_with_the_sentences_of_each_string():
    passages = ["The token expires after 4 hours. It cannot be extended."]

    assert propose(passages, ["expires after 4 hours", "It cannot be extended"], elements=1) == {
        "expected_quotes": [[]],
        "needs_attention": [
            {
                "element": 0,
                "reason": "in_several_items",
                "evidence": ["expires after 4 hours", "It cannot be extended"],
                "sentences": ["The token expires after 4 hours.", "It cannot be extended."],
            }
        ],
    }
