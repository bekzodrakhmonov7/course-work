"""The number rule: a sentence of the answer holding a number its quotes do not hold never reaches the asker. Its quotes
stay in its place, standing alone, as a removed sentence (docs/adr/0023, step 2; GLOSSARY "Removed sentence").

Asked over HTTP, with the fake answering and reranking models of `test_answers_built_from_quotes`.
"""

import pytest

from tests.answers import ask_writing_keeping_the_model, handbook_with_page, ranked, session_of, shown
from tests.api import WikiClient, auth_header
from tests.assistant import set_assistant
from tests.question_records import records

POLICY = "Leave is 10 days a year. Invoices are coded INV-2024. The bonus is 5% from 2026-03-01."
LT_POLICY = "Atostogos – 20 darbo dienų per metus. Sąskaitos žymimos SF-2024. Premija – 7 % nuo 2026 m. kovo 1 d."


async def test_a_sentence_with_a_number_its_quotes_do_not_hold_is_removed_and_its_quotes_stand_alone(
    client: WikiClient,
):
    token, _, _, session_id = await handbook_with_page(client, POLICY)
    ranked(client, "Leave is 10 days a year.")

    events, _ = await ask_writing_keeping_the_model(client, token, session_id, "Leave?", ["You get 14 days of leave [1]."])

    assert shown(events)[:-1] == [("removed", [(1, "Leave is 10 days a year.")])]
    assert events[0].get("content") is None and "reason" not in events[0]
    [record] = await records(client)
    assert (record.end, record.reason) == ("answered", None)
    assert record.removed == [
        {"text": "You get 14 days of leave.", "quote_numbers": [1], "reason": "number", "probability": None}
    ]
    assert [q["number"] for q in record.quotes] == [1]


@pytest.mark.parametrize(
    ("text", "quote", "sentence", "kept"),
    [
        (POLICY, "Invoices are coded INV-2024.", "The code is INV-2024 [1].", True),
        (POLICY, "Invoices are coded INV-2024.", "The code is inv-2024 [1].", True),
        (POLICY, "Invoices are coded INV-2024.", "The code is INV-2025 [1].", False),
        (POLICY, "The bonus is 5% from 2026-03-01.", "A 5% bonus starts on 2026-03-01 [1].", True),
        (POLICY, "The bonus is 5% from 2026-03-01.", "A 15% bonus starts on 2026-03-01 [1].", False),
        (POLICY, "The bonus is 5% from 2026-03-01.", "A 5% bonus starts on 2026-03-10 [1].", False),
        (LT_POLICY, "Atostogos – 20 darbo dienų per metus.", "Atostogų yra 20 dienų [1].", True),
        (LT_POLICY, "Atostogos – 20 darbo dienų per metus.", "Atostogų yra 25 dienos [1].", False),
        (LT_POLICY, "Sąskaitos žymimos SF-2024.", "Kodas – SF-2024 [1].", True),
        (LT_POLICY, "Sąskaitos žymimos SF-2024.", "Kodas – SF-2042 [1].", False),
        (LT_POLICY, "Premija – 7 % nuo 2026 m. kovo 1 d.", "Nuo 2026 m. kovo 1 d. premija yra 7 % [1].", True),
        (LT_POLICY, "Premija – 7 % nuo 2026 m. kovo 1 d.", "Nuo 2026 m. kovo 1 d. premija yra 17 % [1].", False),
        (LT_POLICY, "Premija – 7 % nuo 2026 m. kovo 1 d.", "Nuo 2025 m. kovo 1 d. premija yra 7 % [1].", False),
    ],
)
async def test_codes_dates_and_percentages_must_stand_spelled_the_same_in_the_quotes(
    client: WikiClient, text: str, quote: str, sentence: str, kept: bool
):
    token, _, _, session_id = await handbook_with_page(client, text)
    # The one sentence given, so quote number 1 wherever it stands in the page.
    ranked(client, quote)
    await set_assistant(client, auth_header(token), sentences_given=1, neighbours_each_side=0)

    events, _ = await ask_writing_keeping_the_model(client, token, session_id, "?", [sentence])

    assert [e["type"] for e in events] == ["sentence" if kept else "removed", "done"]


async def test_the_numbers_of_every_quote_named_count_and_quote_numbers_are_not_numbers_of_the_sentence(
    client: WikiClient,
):
    token, _, _, session_id = await handbook_with_page(client, POLICY)
    ranked(client, "Leave is 10 days a year.", "Invoices are coded INV-2024.")

    events, _ = await ask_writing_keeping_the_model(client, token, session_id, "?", ["Take 10 days and code it INV-2024 [1][2]."])

    assert shown(events)[:-1] == [
        (
            "sentence",
            "Take 10 days and code it INV-2024.",
            [1, 2],
            [(1, "Leave is 10 days a year."), (2, "Invoices are coded INV-2024.")],
        )
    ]


async def test_a_quote_is_shown_once_whether_its_sentence_was_kept_or_removed(client: WikiClient):
    token, _, _, session_id = await handbook_with_page(client, POLICY)
    ranked(client, "Leave is 10 days a year.", "Invoices are coded INV-2024.")

    events, _ = await ask_writing_keeping_the_model(
        client,
        token,
        session_id,
        "?",
        ["Leave is 12 days [1]. Leave is 10 days [1]. Code INV-2024 [2]. Code INV-2023 [2]."],
    )

    # A removed sentence whose quotes were all shown already leaves nothing in sight, not even its note.
    assert shown(events)[:-1] == [
        ("removed", [(1, "Leave is 10 days a year.")]),
        ("sentence", "Leave is 10 days.", [1], []),
        ("sentence", "Code INV-2024.", [2], [(2, "Invoices are coded INV-2024.")]),
    ]
    [record] = await records(client)
    assert [(r["text"], r["reason"]) for r in record.removed] == [
        ("Leave is 12 days.", "number"),
        ("Code INV-2023.", "number"),
    ]
    [_, answer] = (await session_of(client, token, session_id))["messages"]
    assert [p["kind"] for p in answer["parts"]] == ["removed", "verified", "verified"]


async def test_an_answer_whose_every_sentence_was_removed_is_answered_by_its_quotes(client: WikiClient):
    token, _, _, session_id = await handbook_with_page(client, POLICY)
    ranked(client, "Leave is 10 days a year.", "Invoices are coded INV-2024.")

    events, _ = await ask_writing_keeping_the_model(client, token, session_id, "?", ["Leave is 12 days [1]. Code INV-2023 [2]."])

    assert [e["type"] for e in events] == ["removed", "removed", "done"]
    assert events[-1]["grounded"] is True
    [record] = await records(client)
    assert (record.end, record.reason, record.named) == ("answered", None, [1, 2])
    assert [(r["text"], r["quote_numbers"], r["reason"]) for r in record.removed] == [
        ("Leave is 12 days.", [1], "number"),
        ("Code INV-2023.", [2], "number"),
    ]
    [_, answer] = (await session_of(client, token, session_id))["messages"]
    assert answer["content"] == ""
    assert [(p["kind"], [q["content"] for q in p["quotes"]]) for p in answer["parts"]] == [
        ("removed", ["Leave is 10 days a year."]),
        ("removed", ["Invoices are coded INV-2024."]),
    ]
    assert "text" not in answer["parts"][0]


async def test_a_removed_sentence_keeps_its_place_among_the_answers_parts_without_its_text(client: WikiClient):
    token, _, _, session_id = await handbook_with_page(client, POLICY)
    ranked(client, "Leave is 10 days a year.", "Invoices are coded INV-2024.")

    await ask_writing_keeping_the_model(client, token, session_id, "?", ["Code INV-2024 [2]. Leave is 14 days [1]."])

    [_, answer] = (await session_of(client, token, session_id))["messages"]
    assert answer["content"] == "Code INV-2024."
    assert [(p["kind"], p.get("text"), [q["number"] for q in p["quotes"]]) for p in answer["parts"]] == [
        ("verified", "Code INV-2024.", [2]),
        ("removed", None, [1]),
    ]
    assert "14 days" not in str(answer["parts"])  # the ids of the quotes may hold "14"
