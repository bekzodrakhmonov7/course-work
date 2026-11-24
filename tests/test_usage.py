"""A system administrator sees usage: for a period, per hub and per person, how many questions were asked and how many
tokens went in and out, derived from the question records and counting a missing token count as 0. Numbers and names
only, never a question or an answer (FR-21). Each reading is one security event (SR-13).

Questions are asked over HTTP with the fake answering model, reporting tokens as `usage` says, and the test clock.
"""

import json

from tests.api import (
    WikiClient,
    add_first_system_administrator,
    add_user,
    login,
    security_events,
    signed_in,
    time_passes,
)
from tests.hubs import add_member, create_hub, remove_member
from tests.test_chat import add_indexed_page, ask, start_session

# The test clock starts at 09:30 UTC on 2026-11-17.
NOVEMBER_17 = {"from": "2026-11-17T00:00:00Z", "to": "2026-11-18T00:00:00Z"}


async def usage(client: WikiClient, reader: dict, **query) -> dict:
    response = await client.get("/admin/usage", headers=await signed_in(client, reader), params=query)
    assert response.status_code == 200, response.text
    return response.json()


async def asking(client: WikiClient, token: str, session_id: str, question: str, tokens: tuple[int, int] | None):
    answering = client.providers.local.answering
    answering.usage = tokens and {"input_tokens": tokens[0], "output_tokens": tokens[1], "total_tokens": sum(tokens)}
    response = await ask(client, token, session_id, question)
    assert response.status_code == 200, response.text


async def _wiki(client: WikiClient) -> dict:
    """Ann, the first system administrator, made "Handbook hub" and "Guide hub", each with an indexed page, besides the
    "Starter Hub" every wiki has; Bob is a viewer of "Handbook hub"."""
    ann = await add_first_system_administrator(client, "ann@example.com")
    ann_token = await login(client, "ann@example.com")
    handbook, _ = await add_indexed_page(client, ann_token, "Handbook", "handbook text")
    guide, _ = await add_indexed_page(client, ann_token, "Guide", "guide text")
    bob = await add_user(client, "bob@example.com", full_name="Bob Builder")
    await add_member(client, ann_token, handbook, bob["id"], "viewer")
    bob_token = await login(client, "bob@example.com")
    return {
        "ann": ann,
        "ann_token": ann_token,
        "bob": bob,
        "bob_token": bob_token,
        "handbook": handbook,
        "guide": guide,
    }


async def test_questions_and_tokens_are_summed_per_hub_and_per_person_across_hubs_and_within_each(client: WikiClient):
    w = await _wiki(client)
    ann_handbook = await start_session(client, w["ann_token"], w["handbook"])
    ann_guide = await start_session(client, w["ann_token"], w["guide"])
    bob_handbook = await start_session(client, w["bob_token"], w["handbook"])
    await asking(client, w["ann_token"], ann_handbook, "handbook one", (100, 10))
    await asking(client, w["ann_token"], ann_handbook, "handbook two", (200, 20))
    # A provider that reports no tokens: the question counts, its tokens as 0.
    await asking(client, w["ann_token"], ann_guide, "guide one", None)
    await asking(client, w["bob_token"], bob_handbook, "handbook three", (50, 5))
    # The next day, outside the period.
    await time_passes(client, days=1)
    await asking(client, w["bob_token"], bob_handbook, "handbook four", (1000, 1000))

    figures = await usage(client, w["ann"], **NOVEMBER_17)

    handbook = {"hub_id": w["handbook"], "name": "Handbook hub"}
    guide = {"hub_id": w["guide"], "name": "Guide hub"}
    assert figures["hubs"] == [
        {**guide, "questions": 1, "tokens_in": 0, "tokens_out": 0},
        {**handbook, "questions": 3, "tokens_in": 350, "tokens_out": 35},
        {"hub_id": figures["hubs"][2]["hub_id"], "name": "Starter Hub", "questions": 0, "tokens_in": 0, "tokens_out": 0},
    ]
    assert figures["people"] == [
        {
            "user_id": w["ann"]["id"],
            "name": "ann",
            "email": "ann@example.com",
            "questions": 3,
            "tokens_in": 300,
            "tokens_out": 30,
            "per_hub": [
                {**guide, "questions": 1, "tokens_in": 0, "tokens_out": 0},
                {**handbook, "questions": 2, "tokens_in": 300, "tokens_out": 30},
            ],
        },
        {
            "user_id": w["bob"]["id"],
            "name": "Bob Builder",
            "email": "bob@example.com",
            "questions": 1,
            "tokens_in": 50,
            "tokens_out": 5,
            "per_hub": [{**handbook, "questions": 1, "tokens_in": 50, "tokens_out": 5}],
        },
    ]

    # The period's end is exclusive and its start inclusive: the next day alone holds Bob's last question.
    next_day = await usage(client, w["ann"], **{"from": "2026-11-18T00:00:00Z", "to": "2026-11-19T00:00:00Z"})
    assert [(h["name"], h["questions"], h["tokens_in"]) for h in next_day["hubs"]] == [
        ("Guide hub", 0, 0),
        ("Handbook hub", 1, 1000),
        ("Starter Hub", 0, 0),
    ]
    assert [(p["name"], p["questions"]) for p in next_day["people"]] == [("Bob Builder", 1)]
    # Without a period, every record kept.
    everything = await usage(client, w["ann"])
    assert [(h["name"], h["questions"]) for h in everything["hubs"]] == [("Guide hub", 1), ("Handbook hub", 4), ("Starter Hub", 0)]


async def test_a_hub_without_questions_shows_zero_and_a_person_without_none(client: WikiClient):
    w = await _wiki(client)
    empty = await create_hub(client, w["ann_token"], "Empty")

    figures = await usage(client, w["ann"], **NOVEMBER_17)

    assert [(h["hub_id"], h["questions"]) for h in figures["hubs"][:3]] == [
        (empty["id"], 0),
        (w["guide"], 0),
        (w["handbook"], 0),
    ]
    assert [(h["name"], h["questions"]) for h in figures["hubs"][3:]] == [("Starter Hub", 0)]
    assert figures["people"] == []


async def test_the_questions_of_deleted_chat_sessions_and_removed_members_still_count(client: WikiClient):
    w = await _wiki(client)
    bob_handbook = await start_session(client, w["bob_token"], w["handbook"])
    await asking(client, w["bob_token"], bob_handbook, "handbook one", (100, 10))
    deleted = await client.delete(f"/chat/sessions/{bob_handbook}", headers=await signed_in(client, w["bob"]))
    assert deleted.status_code == 204
    assert (await remove_member(client, w["ann_token"], w["handbook"], w["bob"]["id"])).status_code == 204

    figures = await usage(client, w["ann"], **NOVEMBER_17)

    assert [(h["name"], h["questions"], h["tokens_in"]) for h in figures["hubs"]] == [
        ("Guide hub", 0, 0),
        ("Handbook hub", 1, 100),
        ("Starter Hub", 0, 0),
    ]
    assert [(p["email"], p["questions"], p["tokens_out"]) for p in figures["people"]] == [("bob@example.com", 1, 10)]


async def test_the_usage_holds_no_question_or_answer_asked(client: WikiClient):
    w = await _wiki(client)
    session_id = await start_session(client, w["bob_token"], w["handbook"])
    client.providers.local.answering.answer = ["Holidays are booked in the portal."]
    await asking(client, w["bob_token"], session_id, "How do I book my holidays?", (100, 10))

    served = json.dumps(await usage(client, w["ann"], **NOVEMBER_17))

    assert "holidays" not in served.lower()
    assert "portal" not in served


async def test_only_a_system_administrator_sees_the_usage(client: WikiClient):
    w = await _wiki(client)

    refused = await client.get("/admin/usage", headers=await signed_in(client, w["bob"]))

    assert (refused.status_code, refused.json()["detail"]) == (403, "Administrator access required")
    assert (await client.get("/admin/usage")).status_code == 401


async def test_each_reading_is_one_usage_viewed_event_with_the_actor_and_the_period(client: WikiClient):
    w = await _wiki(client)

    await usage(client, w["ann"])
    await usage(client, w["ann"], **NOVEMBER_17)
    assert (await client.get("/admin/usage", headers=await signed_in(client, w["bob"]))).status_code == 403

    events = await security_events(client, type="usage_viewed")
    assert [(e["actor"]["email"], e["hub"], e["outcome"], e["details"]) for e in events] == [
        ("ann@example.com", None, "success", {"from": "2026-11-17T00:00:00+00:00", "to": "2026-11-18T00:00:00+00:00"}),
        ("ann@example.com", None, "success", {}),
    ]
