"""Ten sessions at once on the D7 volume (Table 12, row NFR-01 to NFR-03): first words within 4 s for at least 90% of
the answerable questions; 10 accounts in 10 hubs, 10 questions each, generated from the volume's own text."""

import random
from pathlib import Path

from evaluation.harness.fixture import Account, Fixture, Hub, Item, Version
from evaluation.harness.sessions import decide_retrieval, decide_sessions, questions_of, sections_of


def test_the_sections_of_a_page_are_its_headings():
    html = "<h2>Requesting the travel form</h2>\n<p>A new colleague should review the travel form.</p>\n<h2>Checking the glossary</h2>"

    assert sections_of(html) == ["Requesting the travel form", "Checking the glossary"]


def volume(tmp_path: Path) -> Fixture:
    hubs = tuple(Hub(f"V0{n}", f"Hub {n}", "", "any_configured_provider", "default", False) for n in (1, 2))
    accounts = (
        Account("first-system-administrator", "a@x.example", "Admin", "system_administrator", {}),
        Account("arlen.ashcombe", "aa@x.example", "Arlen Ashcombe", "user", {"V01": "hub_administrator"}),
        Account("brisa.brightwell", "bb@x.example", "Brisa Brightwell", "user", {"V02": "hub_administrator"}),
        Account("corvin.calloway", "cc@x.example", "Corvin Calloway", "user", {"V01": "editor"}),
    )
    items = []
    for hub in ("V01", "V02"):
        for n in range(3):
            path = tmp_path / f"{hub}-{n}.html"
            path.write_text(f"<h2>Checking the glossary {n}</h2><p>x</p><h2>Sharing the tool kit {n}</h2><p>y</p>")
            items.append(Item(f"{hub}-P{n}", hub, "page", (Version(1, path, "corvin.calloway"),), title=f"Guide {hub} {n}"))
    return Fixture(hubs=hubs, accounts=accounts, items=tuple(items))


def test_each_hubs_administrator_gets_questions_from_its_own_hubs_pages_alike_for_one_seed(tmp_path):
    fixture = volume(tmp_path)

    asked = questions_of(fixture, random.Random(5), per_account=2)
    again = questions_of(fixture, random.Random(5), per_account=2)

    assert asked == again
    assert [(q["account"], q["hub"]) for q in asked] == [("arlen.ashcombe", "V01")] * 2 + [("brisa.brightwell", "V02")] * 2
    for q in asked:
        assert q["item"].startswith(q["hub"])
        assert q["section"].lower() in q["question"].lower() and q["title"] in q["question"]


def test_the_criterion_is_first_words_within_the_bound_for_ninety_percent_of_the_answerable_questions():
    lines = [{"first_words_ms": 3000, "outcome": "answered"}] * 90 + [{"first_words_ms": 5000, "outcome": "answered"}] * 10

    assert decide_sessions(lines, bound_ms=4000, share=0.9)["passed"] is True
    lines[0] = {"first_words_ms": None, "outcome": "error"}
    decided = decide_sessions(lines, bound_ms=4000, share=0.9)
    assert decided["passed"] is False and decided["within"] == 89 and decided["questions"] == 100


def test_the_retrieval_criterion_is_the_95th_percentile_of_the_records_search_times_by_nearest_rank():
    lines = [{"search_ms": 200}] * 95 + [{"search_ms": 1800}] * 5

    decided = decide_retrieval(lines)
    assert decided["passed"] is True
    assert (decided["p50_ms"], decided["p95_ms"], decided["max_ms"], decided["within"]) == (200, 200, 1800, 95)
    lines[0] = {"search_ms": 1501}
    assert decide_retrieval(lines)["passed"] is False and decide_retrieval(lines)["p95_ms"] == 1501
    # A question without a retrieval time (an error, no record) fails it, however fast the others were.
    lines = [{"search_ms": 200}] * 99 + [{"search_ms": None}]
    decided = decide_retrieval(lines)
    assert decided["passed"] is False and decided["timed"] == 99
    assert decide_retrieval([{"search_ms": None}])["passed"] is False
