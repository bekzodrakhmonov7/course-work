"""A hub's editors and hub administrators read its gap report: one gap per question that ended "not found", the same
question counting once, with the text and reason of its latest asking, how many times it was asked and the day, never
who asked nor the time of day (GLOSSARY "Gap report"). It is read only, archived hub or not. Each opening is one
security event (SR-13, SR-15).

The questions are asked over HTTP with the fake answering model of `tests.test_not_found` and the test clock.
"""

import asyncio
from datetime import timedelta
from types import SimpleNamespace

from tests.answers import ask_writing, below_the_relevance_limit, handbook
from tests.api import (
    WikiClient,
    add_system_administrator,
    add_user,
    auth_header,
    login,
    security_events,
    signed_in,
    time_passes,
)
from tests.chat import start_session
from tests.hubs import add_member, archive, create_hub, remove_member
from tests.question_records import ask_and_leave, ask_in_the_past, records, run_the_removal

# What a model writes that names no quote: the question ends "not found", unanswered. A question ends unrelated
# without the model (the relevance limit, `below_the_relevance_limit`).
UNANSWERED = ["The handbook does not tell."]
UNRELATED = UNANSWERED  # the reason does not matter where it is used


async def gap_report(client: WikiClient, hub_id: str, headers: dict) -> list[dict]:
    response = await client.get(f"/hubs/{hub_id}/gap-report", headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


async def test_a_question_asked_twice_is_one_gap_counted_twice_with_the_day_it_was_last_asked(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "What about holidays?", UNANSWERED)
    await time_passes(client, days=1)
    await ask_writing(client, token, session_id, "What about holidays?", UNANSWERED)

    assert await gap_report(client, hub_id, auth_header(token)) == [
        {"question": "What about holidays?", "times_asked": 2, "last_asked_on": "2026-11-18", "reason": "unanswered"},
    ]


async def test_a_gap_shows_the_utc_day_and_reason_of_its_latest_asking_and_no_time(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "What about holidays?", UNANSWERED)
    # From 09:30 on the 17th to 23:30 on the 19th, UTC.
    await time_passes(client, days=2, hours=14)
    # The first question of a new session, its best sentence below the relevance limit: unrelated.
    below_the_relevance_limit(client)
    await ask_writing(client, token, await start_session(client, token, hub_id), "What about holidays?", UNANSWERED)

    assert await gap_report(client, hub_id, auth_header(token)) == [
        {"question": "What about holidays?", "times_asked": 2, "last_asked_on": "2026-11-19", "reason": "unrelated"},
    ]


async def test_the_most_asked_gaps_come_first_and_the_most_recently_asked_between_equals(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    for question in ("Where is the canteen?", "Who signs form F-17?", "Where is the canteen?", "Where do I park?"):
        await ask_writing(client, token, session_id, question, UNRELATED)
        client.clock.pass_(minutes=1)
    # Differently worded questions stay apart, and a question in Cyrillic keeps its letters (й is not и).
    for question in ("Где мой отпуск?", "Где мои отпуск?"):
        await ask_writing(client, token, session_id, question, UNANSWERED)
        client.clock.pass_(minutes=1)

    report = await gap_report(client, hub_id, auth_header(token))

    assert [(g["question"], g["times_asked"]) for g in report] == [
        ("Where is the canteen?", 2),
        ("Где мои отпуск?", 1),
        ("Где мой отпуск?", 1),
        ("Where do I park?", 1),
        ("Who signs form F-17?", 1),
    ]


async def test_case_spacing_end_punctuation_and_latin_marks_fold_into_one_gap_shown_as_last_asked(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    for question in (
        "How do I book leave?",
        "  how do I   book\tleave",
        "Kā pieteikt atvaļinājumu?",
        "Ka pieteikt atvalinajumu",
        # Punctuation inside the text counts.
        "How do I book leave, then?",
        "...HOW DO I BOOK LEAVE!!",
    ):
        await ask_writing(client, token, session_id, question, UNRELATED)
        client.clock.pass_(minutes=1)

    report = await gap_report(client, hub_id, auth_header(token))

    assert [(g["question"], g["times_asked"]) for g in report] == [
        ("...HOW DO I BOOK LEAVE!!", 3),
        ("Ka pieteikt atvalinajumu", 2),
        ("How do I book leave, then?", 1),
    ]


async def test_answered_and_failed_questions_and_another_hubs_are_not_in_the_report(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "What about holidays?", UNANSWERED)
    await ask_writing(client, token, session_id, "handbook", ["The handbook says so [1]."])

    async def answer_then_fail(messages):
        yield SimpleNamespace(content="The hand")
        raise RuntimeError("502 the model went away")

    client.providers.local.answering = SimpleNamespace(astream=answer_then_fail)
    failed = await client.post(
        f"/chat/sessions/{session_id}/messages", headers=auth_header(token), json={"content": "handbook again"}
    )
    assert failed.status_code == 200, failed.text
    other = await create_hub(client, token, "Other")
    await ask_writing(client, token, await start_session(client, token, other["id"]), "Anything?", [])
    assert sorted(r.end for r in await records(client)) == ["answered", "failed", "not_found", "not_found"]

    assert [g["question"] for g in await gap_report(client, hub_id, auth_header(token))] == ["What about holidays?"]


async def test_a_question_the_asker_stops_is_not_counted(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "What about holidays?", UNANSWERED)

    async def answer_slowly(messages):
        yield SimpleNamespace(content="Handbook [1]. The hand")
        await asyncio.Event().wait()  # the rest never comes before the asker leaves

    client.providers.local.answering = SimpleNamespace(astream=answer_slowly)
    await asyncio.wait_for(ask_and_leave(client, token, session_id, "What about holidays?"), timeout=10)
    assert [r.end for r in await records(client)] == ["not_found", "stopped"]

    [gap] = await gap_report(client, hub_id, auth_header(token))
    assert gap["times_asked"] == 1


async def test_a_question_stays_counted_after_its_chat_session_is_deleted_and_its_asker_removed(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    asker = await add_user(client, "asker2@example.com")
    await add_member(client, token, hub_id, asker["id"], "viewer")
    asker_token = await login(client, "asker2@example.com")
    asker_session = await start_session(client, asker_token, hub_id)
    await ask_writing(client, asker_token, asker_session, "What about holidays?", UNANSWERED)
    await ask_writing(client, token, session_id, "What about holidays?", UNANSWERED)

    deleted = await client.delete(f"/chat/sessions/{asker_session}", headers=auth_header(asker_token))
    assert deleted.status_code == 204
    assert (await remove_member(client, token, hub_id, asker["id"])).status_code == 204
    assert (await client.delete(f"/chat/sessions/{session_id}", headers=auth_header(token))).status_code == 204

    [gap] = await gap_report(client, hub_id, auth_header(token))
    assert gap["times_asked"] == 2


async def test_a_record_removed_at_the_end_of_its_period_no_longer_counts(client: WikiClient):
    ask_in_the_past(client)
    token, hub_id, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "What about holidays?", UNANSWERED)
    await ask_writing(client, token, session_id, "Where do I park?", UNRELATED)
    await time_passes(client, days=1)
    await ask_writing(client, token, session_id, "What about holidays?", UNANSWERED)

    await time_passes(client, to=(await records(client))[0].kept_until + timedelta(minutes=1))
    await run_the_removal(client)

    assert await gap_report(client, hub_id, auth_header(token)) == [
        {"question": "What about holidays?", "times_asked": 1, "last_asked_on": "2023-11-19", "reason": "unanswered"},
    ]


async def test_only_an_editor_or_hub_administrator_of_the_hub_reads_the_report(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "What about holidays?", UNANSWERED)
    editor = await add_user(client, "editor@example.com")
    viewer = await add_user(client, "viewer@example.com")
    stranger = await add_user(client, "stranger@example.com")
    # A system administrator who is a viewer of the hub, and one who is not a member.
    system_viewer = await add_system_administrator(client, "system-viewer@example.com")
    system_outsider = await add_system_administrator(client, "system-outsider@example.com")
    for user, role in ((editor, "editor"), (viewer, "viewer"), (system_viewer, "viewer")):
        await add_member(client, token, hub_id, user["id"], role)

    answers = {}
    for user in (editor, viewer, stranger, system_viewer, system_outsider):
        response = await client.get(f"/hubs/{hub_id}/gap-report", headers=await signed_in(client, user))
        body = response.json()
        answers[user["email"]] = (response.status_code, len(body) if response.status_code == 200 else body["detail"])

    # The hub administrator is the first system administrator, who made the hub.
    assert len(await gap_report(client, hub_id, auth_header(token))) == 1
    assert answers == {
        "editor@example.com": (200, 1),
        "viewer@example.com": (403, "Insufficient hub role"),
        "stranger@example.com": (403, "Hub access required"),
        "system-viewer@example.com": (403, "Insufficient hub role"),
        "system-outsider@example.com": (403, "Hub access required"),
    }
    assert (await client.get(f"/hubs/{hub_id}/gap-report")).status_code == 401


async def test_the_report_is_read_in_a_hub_without_its_embedding_model_and_in_an_archived_hub(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "What about holidays?", UNANSWERED)

    await client.providers.unregister("local", "fake-embedding")
    assert (await client.get(f"/hubs/{hub_id}", headers=auth_header(token))).json()["without_embedding_model"] is True
    assert [g["question"] for g in await gap_report(client, hub_id, auth_header(token))] == ["What about holidays?"]
    await client.providers.restore()

    assert [g["question"] for g in await gap_report(client, hub_id, auth_header(token))] == ["What about holidays?"]

    assert (await archive(client, token, hub_id)).status_code == 200
    assert [g["question"] for g in await gap_report(client, hub_id, auth_header(token))] == ["What about holidays?"]


async def test_each_opening_is_one_gap_report_viewed_event_with_the_actor_and_the_hub_and_a_refusal_none(
    client: WikiClient,
):
    token, hub_id, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "What about holidays?", UNANSWERED)
    editor = await add_user(client, "editor@example.com")
    viewer = await add_user(client, "viewer@example.com")
    for user, role in ((editor, "editor"), (viewer, "viewer")):
        await add_member(client, token, hub_id, user["id"], role)

    await gap_report(client, hub_id, auth_header(token))
    await gap_report(client, hub_id, await signed_in(client, editor))
    refused = await client.get(f"/hubs/{hub_id}/gap-report", headers=await signed_in(client, viewer))

    assert refused.status_code == 403
    events = await security_events(client, type="gap_report_viewed")
    assert [(e["actor"]["email"], e["hub"]["id"], e["outcome"], e["details"]) for e in events] == [
        ("editor@example.com", hub_id, "success", {}),
        ("asker@example.com", hub_id, "success", {}),
    ]
    assert "holidays" not in str(events)
