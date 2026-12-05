"""The checking model: a sentence of the answer that passed the number rule reaches the asker only if its meaning
follows from its quotes. The quotes it names, joined in the order it names them, are the premise and the sentence is
the hypothesis; an entailment probability below the checking limit removes it, as the number rule does, and its quotes
stand alone (docs/adr/0023, step 3; GLOSSARY "Checking model", "Removed sentence").

Asked over HTTP, with the fake answering and reranking models of `test_answers_built_from_quotes`; the fake checking
model answers by the table of pairs each test gives it. The checking limit of the tests' configuration is 0.5.
"""

from tests.answers import ask_writing_keeping_the_model, handbook_with_page, ranked, session_of, shown
from tests.api import WikiClient
from tests.question_records import records

POLICY = "Staff must not share the door code. Visitors may park in the yard. Leave is 10 days a year."
LT_POLICY = "Darbuotojams draudžiama atskleisti durų kodą. Lankytojai gali statyti automobilius kieme."


def entails(client: WikiClient, table: dict[tuple[str, str], float]) -> None:
    """The checking model answers each (premise, hypothesis) of `table` with its probability, any other with 1."""
    client.providers.checking.table = table


async def test_a_sentence_that_follows_from_its_quote_is_shown_and_the_record_names_the_checking_model(
    client: WikiClient,
):
    token, _, _, session_id = await handbook_with_page(client, POLICY)
    ranked(client, "Staff must not share the door code.")
    entails(client, {("Staff must not share the door code.", "The door code is not to be shared."): 0.97})

    events, _ = await ask_writing_keeping_the_model(client, token, session_id, "Door code?", ["The door code is not to be shared [1]."])

    assert shown(events) == [
        ("sentence", "The door code is not to be shared.", [1], [(1, "Staff must not share the door code.")]),
        ("done", None),
    ]
    assert client.providers.checking.asked == [
        ("Staff must not share the door code.", "The door code is not to be shared.")
    ]
    [record] = await records(client)
    assert (record.end, record.removed, record.checking_model) == ("answered", [], "fake-checking")


async def test_a_sentence_whose_meaning_does_not_follow_is_removed_and_the_record_keeps_its_probability(
    client: WikiClient,
):
    token, _, _, session_id = await handbook_with_page(client, POLICY)
    ranked(client, "Staff must not share the door code.")
    entails(client, {("Staff must not share the door code.", "Staff may share the door code."): 0.08})

    events, _ = await ask_writing_keeping_the_model(client, token, session_id, "Door code?", ["Staff may share the door code [1]."])

    assert shown(events) == [("removed", [(1, "Staff must not share the door code.")]), ("done", None)]
    assert "content" not in events[0] or events[0]["content"] is None
    [record] = await records(client)
    assert (record.end, record.reason) == ("answered", None)
    assert record.removed == [
        {"text": "Staff may share the door code.", "quote_numbers": [1], "reason": "checking", "probability": 0.08}
    ]
    [_, answer] = (await session_of(client, token, session_id))["messages"]
    assert answer["content"] == ""
    assert "may share" not in str(answer["parts"])


async def test_the_premise_is_the_quotes_named_joined_in_the_order_the_sentence_names_them(client: WikiClient):
    token, _, _, session_id = await handbook_with_page(client, POLICY)
    ranked(client, "Staff must not share the door code.", "Visitors may park in the yard.")

    await ask_writing_keeping_the_model(client, token, session_id, "?", ["Visitors park in the yard and staff keep the code [2][1]."])

    assert client.providers.checking.asked == [
        (
            "Visitors may park in the yard. Staff must not share the door code.",
            "Visitors park in the yard and staff keep the code.",
        )
    ]


async def test_a_sentence_the_number_rule_removed_is_not_checked(client: WikiClient):
    token, _, _, session_id = await handbook_with_page(client, POLICY)
    ranked(client, "Leave is 10 days a year.")

    events, _ = await ask_writing_keeping_the_model(client, token, session_id, "Leave?", ["Leave is 14 days a year [1]."])

    assert [e["type"] for e in events] == ["removed", "done"]
    assert client.providers.checking.asked == []
    [record] = await records(client)
    assert [(r["reason"], r["probability"]) for r in record.removed] == [("number", None)]


async def test_a_lithuanian_sentence_whose_obligation_changed_is_removed(client: WikiClient):
    token, _, _, session_id = await handbook_with_page(client, LT_POLICY)
    ranked(client, "Darbuotojams draudžiama atskleisti durų kodą.")
    entails(client, {("Darbuotojams draudžiama atskleisti durų kodą.", "Darbuotojai gali atskleisti durų kodą."): 0.31})

    events, _ = await ask_writing_keeping_the_model(client, token, session_id, "Kodas?", ["Darbuotojai gali atskleisti durų kodą [1]."])

    assert shown(events) == [("removed", [(1, "Darbuotojams draudžiama atskleisti durų kodą.")]), ("done", None)]
    [record] = await records(client)
    assert [(r["reason"], r["probability"]) for r in record.removed] == [("checking", 0.31)]


async def test_a_probability_at_the_checking_limit_keeps_the_sentence(client: WikiClient):
    token, _, _, session_id = await handbook_with_page(client, POLICY)
    ranked(client, "Visitors may park in the yard.")
    entails(client, {("Visitors may park in the yard.", "Visitors park in the yard."): 0.5})

    events, _ = await ask_writing_keeping_the_model(client, token, session_id, "Parking?", ["Visitors park in the yard [1]."])

    assert [e["type"] for e in events] == ["sentence", "done"]


# ---------- unavailable models ----------


async def test_without_the_checking_model_every_sentence_naming_a_quote_shows_its_quotes_alone_and_no_words(
    client: WikiClient,
):
    token, _, _, session_id = await handbook_with_page(client, POLICY)
    ranked(client, "Staff must not share the door code.", "Visitors may park in the yard.")
    client.providers.checking.unreachable = True

    events, _ = await ask_writing_keeping_the_model(
        client,
        token,
        session_id,
        "?",
        ["Keep the code [1]. Nothing here. Visitors park in the yard [2]. Staff keep it [1]."],
    )

    assert shown(events) == [
        ("unchecked", [(1, "Staff must not share the door code.")]),
        ("unchecked", [(2, "Visitors may park in the yard.")]),
        ("unchecked", []),
        ("done", None),
    ]
    assert all(e.get("content") is None for e in events)
    assert events[-1]["grounded"] is True
    [record] = await records(client)
    assert (record.end, record.reason, record.named, record.checking_model) == (
        "answered",
        None,
        [1, 2],
        "fake-checking",
    )
    assert [(r["text"], r["reason"], r["probability"]) for r in record.removed] == [
        ("Keep the code.", "unchecked", None),
        ("Visitors park in the yard.", "unchecked", None),
        ("Staff keep it.", "unchecked", None),
    ]
    [_, answer] = (await session_of(client, token, session_id))["messages"]
    assert answer["content"] == ""
    assert [(p["kind"], [q["number"] for q in p["quotes"]]) for p in answer["parts"]] == [
        ("unchecked", [1]),
        ("unchecked", [2]),
        ("unchecked", []),
    ]
    assert "Keep the code" not in str(answer["parts"])


async def test_once_the_checking_model_failed_every_later_sentence_is_unchecked_even_one_the_number_rule_removes(
    client: WikiClient,
):
    token, _, _, session_id = await handbook_with_page(client, POLICY)
    ranked(client, "Leave is 10 days a year.", "Visitors may park in the yard.")
    client.providers.checking.unreachable = True

    events, _ = await ask_writing_keeping_the_model(client, token, session_id, "?", ["Visitors park in the yard [2]. Leave is 14 days [1]."])

    assert [e["type"] for e in events] == ["unchecked", "unchecked", "done"]
    [record] = await records(client)
    assert [(r["text"], r["reason"]) for r in record.removed] == [
        ("Visitors park in the yard.", "unchecked"),
        ("Leave is 14 days.", "unchecked"),
    ]


async def test_without_the_reranking_model_the_question_fails_with_an_error_and_no_answering_model_is_asked(
    client: WikiClient,
):
    token, _, _, session_id = await handbook_with_page(client, POLICY)
    client.providers.reranking.unreachable = True

    events, given = await ask_writing_keeping_the_model(client, token, session_id, "Door code?", ["The code is secret [1]."])

    assert [e["type"] for e in events] == ["error"]
    assert events[0]["content"] == (
        "The wiki cannot judge now which parts of the documentation fit your question. Please try again later, or "
        "tell a system administrator if this goes on."
    )
    assert given == []
    [record] = await records(client)
    assert (record.end, record.model, record.answer) == ("failed", None, "")
    assert [m["role"] for m in (await session_of(client, token, session_id))["messages"]] == ["user"]
