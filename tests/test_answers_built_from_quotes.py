"""An answer is built from quotes: the passages found are cut into sentences, the reranking model picks the best,
numbered as quote numbers in the order of reading, and every sentence the answering model writes reaches the asker
only naming at least one of them, followed by its quotes word for word (docs/adr/0023; GLOSSARY "Quote", "Verified
sentence").

Asked over HTTP. The answering model is fake and writes the chunks each test gives it; the reranking model is fake and
scores each sentence by the table the test gives.
"""

from uuid import UUID

from course_work.models import ChatMessage, ChatMessageRole
from course_work.services.rag.ai_retrieval import PROMPT_VERSION, datamarked
from tests.answers import (
    NOT_FOUND_SENTENCE,
    ask_writing_keeping_the_model,
    handbook_with_page,
    ranked,
    session_of,
    shown,
)
from tests.api import WikiClient, auth_header, run_the_worker
from tests.question_records import records


async def test_the_answer_arrives_a_sentence_at_a_time_each_followed_by_its_quotes(client: WikiClient):
    token, hub_id, page_id, session_id = await handbook_with_page(client)
    ranked(client, "Parking is free for staff.", "The office opens at nine.")

    events, _ = await ask_writing_keeping_the_model(
        client, token, session_id, "Parking and hours?", ["Parking is", " free [2]. The office", " opens at nine [1]."]
    )

    # The sentences given are numbered as they stand in the page, whichever the reranking model scored best.
    assert shown(events)[:2] == [
        ("sentence", "Parking is free.", [2], [(2, "Parking is free for staff.")]),
        ("sentence", "The office opens at nine.", [1], [(1, "The office opens at nine.")]),
    ]
    assert events[2]["type"] == "done" and events[2]["grounded"] is True
    assert events[2]["model"] == {"provider": "local", "name": "local-answering", "location": "on_premises"}
    # Each quote carries its page's title, version and link, as a source does.
    quote = events[0]["quotes"][0]
    assert (quote["title"], quote["version"], quote["page_id"], quote["hub_id"]) == ("Handbook", 1, page_id, hub_id)
    assert (quote["outdated"], quote["gone"]) == (False, None)


async def test_every_sentence_found_is_scored_and_the_best_ten_are_given_with_two_neighbours_to_each_side(
    client: WikiClient,
):
    text = " ".join(f"Rule {n} applies." for n in range(1, 13))
    token, _, _, session_id = await handbook_with_page(client, text)
    ranked(client, *(f"Rule {n} applies." for n in (12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1)))

    _, [messages] = await ask_writing_keeping_the_model(client, token, session_id, "Which rules?", ["Rule 12 applies [1]."])

    [(query, texts)] = client.providers.reranking.asked
    assert (query, sorted(texts)) == ("Which rules?", sorted(f"Rule {n} applies." for n in range(1, 13)))
    system = messages[0].content
    # By default the ten best, rules 12 down to 3, are chosen, and rules 1 and 2, the two sentences before rule 3 in its
    # passage, are given as its neighbours; all numbered from 1 in the order they stand in the page.
    for number in range(1, 13):
        assert f'<sentence id="{number}">\n{datamarked(f"Rule {number} applies.")}\n</sentence>' in system
    assert '<sentence id="13">' not in system
    assert "[[NOT FOUND" not in system
    [record] = await records(client)
    assert record.given_as == ["neighbour"] * 2 + ["chosen"] * 10


async def test_a_sentence_naming_no_quote_given_is_never_shown_and_its_numbers_are_recorded_as_invented(
    client: WikiClient,
):
    token, _, _, session_id = await handbook_with_page(client)
    ranked(client, "Parking is free for staff.")

    events, _ = await ask_writing_keeping_the_model(
        client,
        token,
        session_id,
        "Parking?",
        ["Hello! Parking is free [2]. The garage is closed [7]. See also `[3]` in code. Bye [9][2]."],
    )

    assert shown(events)[:-1] == [
        ("sentence", "Parking is free.", [2], [(2, "Parking is free for staff.")]),
        ("sentence", "Bye.", [2], []),
    ]
    [record] = await records(client)
    assert (record.end, record.invented) == ("unsupported", [7, 9])


async def test_a_quote_is_shown_once_and_a_later_sentence_points_to_it_by_its_number(client: WikiClient):
    token, _, _, session_id = await handbook_with_page(client)
    ranked(client, "Parking is free for staff.", "Lunch is at noon.")

    events, _ = await ask_writing_keeping_the_model(
        client, token, session_id, "Parking?", ["Parking is free [2]. Staff park free [2][3]."]
    )

    assert shown(events)[:-1] == [
        ("sentence", "Parking is free.", [2], [(2, "Parking is free for staff.")]),
        ("sentence", "Staff park free.", [2, 3], [(3, "Lunch is at noon.")]),
    ]


async def test_an_answer_whose_quote_numbers_stand_right_after_each_full_stop_shows_its_sentences_and_their_quotes(
    client: WikiClient,
):
    token, _, _, session_id = await handbook_with_page(client)
    ranked(client, "Parking is free for staff.", "The office opens at nine.")
    as_it_arrives = ["Parking is free.[", "2] The office", " opens at nine.[1", "]"]

    events, _ = await ask_writing_keeping_the_model(client, token, session_id, "Parking and hours?", as_it_arrives)

    # The sentences given are numbered as they stand in the page, whichever the reranking model scored best.
    assert shown(events)[:-1] == [
        ("sentence", "Parking is free.", [2], [(2, "Parking is free for staff.")]),
        ("sentence", "The office opens at nine.", [1], [(1, "The office opens at nine.")]),
    ]
    assert events[-1]["type"] == "done" and events[-1]["grounded"] is True
    [record] = await records(client)
    assert (record.end, record.named, record.invented) == ("answered", [2, 1], [])


async def test_an_answer_showing_no_quote_ends_not_found_unanswered_with_the_fixed_sentence(client: WikiClient):
    token, _, _, session_id = await handbook_with_page(client)

    events, _ = await ask_writing_keeping_the_model(client, token, session_id, "Holidays?", ["The documentation does not say."])

    assert shown(events)[:-1] == [("not_found", NOT_FOUND_SENTENCE)]
    assert events[-1]["type"] == "done" and events[-1]["grounded"] is None
    [record] = await records(client)
    assert (record.end, record.reason, record.answer, record.quotes) == ("not_found", "unanswered", NOT_FOUND_SENTENCE, [])
    # The answering model's own words stay in the record, for the evaluation of what the model wrote.
    assert record.model_answer == "The documentation does not say."
    [_, answer] = (await session_of(client, token, session_id))["messages"]
    assert (answer["content"], answer["parts"]) == (NOT_FOUND_SENTENCE, None)


async def test_only_an_answer_that_ended_not_found_after_the_model_keeps_the_models_words_apart(client: WikiClient):
    token, _, _, session_id = await handbook_with_page(client)
    ranked(client, "Parking is free for staff.")

    await ask_writing_keeping_the_model(client, token, session_id, "Parking?", ["Parking is free [1]."])

    [record] = await records(client)
    assert (record.answer, record.model_answer) == ("Parking is free [1].", None)


async def test_the_answer_is_stored_as_its_parts_in_order_and_its_content_is_the_sentences_joined(client: WikiClient):
    token, _, _, session_id = await handbook_with_page(client)
    ranked(client, "Parking is free for staff.", "The office opens at nine.")

    await ask_writing_keeping_the_model(
        client, token, session_id, "Parking?", ["Parking is free [2]. Doors open at nine [1][2]."]
    )

    [_, answer] = (await session_of(client, token, session_id))["messages"]
    assert answer["content"] == "Parking is free. Doors open at nine."
    assert [
        (p["kind"], p["text"], p["quote_numbers"], [(q["number"], q["content"], q["version"]) for q in p["quotes"]])
        for p in answer["parts"]
    ] == [
        ("verified", "Parking is free.", [2], [(2, "Parking is free for staff.", 1)]),
        ("verified", "Doors open at nine.", [1, 2], [(1, "The office opens at nine.", 1)]),
    ]


async def test_the_question_record_keeps_the_quotes_shown_and_the_prompt_version(client: WikiClient):
    token, _, _, session_id = await handbook_with_page(client)
    ranked(client, "Parking is free for staff.")

    await ask_writing_keeping_the_model(client, token, session_id, "Parking?", ["Parking is free [2]."])

    [record] = await records(client)
    assert (record.end, record.prompt_version, PROMPT_VERSION) == ("answered", 6, 6)
    assert record.answer == "Parking is free [2]."
    [quote] = record.quotes
    assert (quote["number"], quote["text"]) == (2, "Parking is free for staff.")
    assert quote["version_id"] is not None


async def test_a_quote_is_marked_once_its_page_has_a_newer_version(client: WikiClient):
    token, hub_id, page_id, session_id = await handbook_with_page(client)
    ranked(client, "Parking is free for staff.")
    await ask_writing_keeping_the_model(client, token, session_id, "Parking?", ["Parking is free [2]."])

    edited = await client.patch(
        f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token), json={"content": "Parking costs 5 EUR."}
    )
    assert edited.status_code == 200, edited.text
    await run_the_worker(client)

    [_, answer] = (await session_of(client, token, session_id))["messages"]
    [quote] = answer["parts"][0]["quotes"]
    assert (quote["content"], quote["version"], quote["outdated"]) == ("Parking is free for staff.", 1, True)


async def test_the_exchanges_given_are_the_verified_sentences_without_quotes_or_numbers(client: WikiClient):
    token, _, _, session_id = await handbook_with_page(client)
    ranked(client, "Parking is free for staff.")
    await ask_writing_keeping_the_model(client, token, session_id, "Parking?", ["Parking is free [1]. Invented [5]."])

    _, [messages] = await ask_writing_keeping_the_model(client, token, session_id, "And lunch?", ["Lunch is at noon [2]."])

    assert [(type(m).__name__, m.content) for m in messages[1:]] == [
        ("HumanMessage", datamarked("Parking?")),
        ("AIMessage", datamarked("Parking is free.")),
        ("HumanMessage", "And lunch?"),
    ]


async def test_an_answer_stored_before_answers_were_built_from_quotes_reads_as_before(client: WikiClient):
    token, hub_id, page_id, session_id = await handbook_with_page(client)
    source = {
        "chunk_id": "00000000-0000-0000-0000-000000000001",
        "page_id": page_id,
        "hub_id": hub_id,
        "chunk_index": 0,
        "source_type": "page",
        "content": "The office opens at nine.",
        "title": "Handbook",
        "number": 1,
    }
    async with client.sessions() as db:
        db.add(ChatMessage(session_id=UUID(session_id), role=ChatMessageRole.user, content="Hours?"))
        await db.commit()
        db.add(
                ChatMessage(
                    session_id=UUID(session_id),
                    role=ChatMessageRole.assistant,
                    content="It opens at nine [1].",
                    sources=[source],
                    grounded=True,
                )
        )
        await db.commit()

    messages = (await session_of(client, token, session_id))["messages"]

    old = next(m for m in messages if m["role"] == "assistant")
    assert (old["content"], old["parts"], old["grounded"]) == ("It opens at nine [1].", None, True)
    assert [(s["content"], s["number"], s["outdated"]) for s in old["sources"]] == [
        ("The office opens at nine.", 1, False)
    ]

    # Given to the model again without its passage numbers, as before.
    _, [given] = await ask_writing_keeping_the_model(client, token, session_id, "And parking?", ["Parking is free [1]."])
    assert [m.content for m in given[1:3]] == [datamarked("Hours?"), datamarked("It opens at nine.")]
