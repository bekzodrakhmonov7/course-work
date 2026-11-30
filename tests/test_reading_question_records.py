"""A hub's administrators read its question records, newest first, 50 a page, filtered by end and period: the day
each was asked but no time of day, what was asked and answered, how it ended, by which model, the times and tokens,
the passages found and named and the invented passage numbers, never who asked nor the chat session (GLOSSARY
"Question record"). Each page read is one security event.

The questions are asked over HTTP with the fake answering model of `tests.test_not_found` and the test clock.
"""

import uuid
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select

from course_work.models import QuestionRecord, User
from course_work.services.rag.ai_retrieval import PROMPT_VERSION
from tests.api import WikiClient, add_system_administrator, add_user, auth_header, security_events, signed_in
from tests.hubs import add_member, create_hub
from tests.test_archiving_hubs import archive
from tests.test_chat import ask as ask_in_chat
from tests.test_not_found import ask, handbook
from tests.test_question_records import REPORTED

RECORDS = "/hubs/{}/question-records"


async def read(client: WikiClient, hub_id: str, headers: dict, **query) -> dict:
    response = await client.get(RECORDS.format(hub_id), headers=headers, params=query)
    assert response.status_code == 200, response.text
    return response.json()


async def seed(client: WikiClient, hub_id: str, asked_at: list[datetime], end: str = "answered") -> None:
    """Records of `hub_id` asked at the given times, made directly: many questions over HTTP meet the rate limit."""
    async with client.sessions() as db:
        asker = await db.scalar(select(User.id).where(User.email == "asker@example.com"))
        for at in asked_at:
            db.add(
                QuestionRecord(
                    asker_id=asker,
                    hub_id=UUID(hub_id),
                    session_id=uuid.uuid4(),
                    question=f"Seeded at {at.isoformat()}",
                    found=[],
                    answer="Seeded.",
                    end=end,
                    reason="unrelated" if end == "not_found" else None,
                    asked_at=at,
                    total_ms=1,
                    kept_until=at + timedelta(days=365),
                )
            )
        await db.commit()


async def test_a_record_shows_its_day_what_was_asked_and_answered_its_model_times_tokens_and_passages(
    client: WikiClient,
):
    token, hub_id, session_id = await handbook(client)
    answering = client.providers.local.answering
    answering.answer = ["The handbook says so [1].", " See [9]."]
    answering.usage = REPORTED
    answered = await ask_in_chat(client, token, session_id, "handbook")
    assert answered.status_code == 200, answered.text
    [page] = (await client.get(f"/hubs/{hub_id}/pages", headers=auth_header(token))).json()
    page_id = page["id"]
    renamed = await client.patch(f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token), json={"title": "Rules"})
    assert renamed.status_code == 200, renamed.text

    body = await read(client, hub_id, auth_header(token))

    assert (body["total"], body["page"], body["pages"]) == (1, 1, 1)
    [record] = body["records"]
    assert record["asked_on"] == "2026-11-17"
    assert (record["question"], record["answer"]) == ("handbook", "The handbook says so [1]. See [9].")
    assert (record["end"], record["reason"]) == ("unsupported", None)
    assert (record["provider"], record["location"], record["model"]) == ("local", "on_premises", "local-answering")
    assert (record["prompt_version"], record["tokens_in"], record["tokens_out"]) == (PROMPT_VERSION, 812, 37)
    assert all(isinstance(record[ms], int) for ms in ("search_ms", "first_words_ms", "total_ms"))
    assert (record["named"], record["invented"]) == ([1], [9])
    first = record["found"][0]
    assert (first["page_id"], first["attachment_id"], first["title"], first["version_number"]) == (
        page_id,
        None,
        "Rules",
        1,
    )
    assert UUID(first["version_id"]) and UUID(first["passage_id"]) and first["position"] == 0
    assert "distance" in first and "meaning_place" in first and "word_place" in first


async def test_neither_the_asker_nor_the_chat_session_nor_a_time_of_day_is_served(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    await ask(client, token, session_id, "handbook", ["The handbook says so [1]."])

    [record] = (await read(client, hub_id, auth_header(token)))["records"]

    assert set(record) == {
        "id",
        "asked_on",
        "question",
        "answer",
        "end",
        "reason",
        "prompt_version",
        "provider",
        "location",
        "model",
        "search_ms",
        "first_words_ms",
        "total_ms",
        "tokens_in",
        "tokens_out",
        "found",
        "named",
        "invented",
        "quotes",
        "removed",
        "reranking_scores",
        "reranking_model",
        "checking_model",
        "from_memory",
    }
    assert "T" not in record["asked_on"] and ":" not in record["asked_on"]
    assert session_id not in str(record)


async def test_the_records_come_newest_first_50_a_page_with_the_total(client: WikiClient):
    token, hub_id, _ = await handbook(client)
    start = datetime(2026, 11, 1, 9, tzinfo=UTC)
    await seed(client, hub_id, [start + timedelta(hours=i) for i in range(51)])

    first = await read(client, hub_id, auth_header(token))
    second = await read(client, hub_id, auth_header(token), page=2)

    assert (first["total"], first["pages"], len(first["records"])) == (51, 2, 50)
    assert first["records"][0]["question"] == f"Seeded at {(start + timedelta(hours=50)).isoformat()}"
    assert [r["question"] for r in second["records"]] == [f"Seeded at {start.isoformat()}"]
    assert second["page"] == 2


async def test_the_records_are_filtered_by_end_and_by_period_both_days_included(client: WikiClient):
    token, hub_id, _ = await handbook(client)
    await seed(client, hub_id, [datetime(2026, 11, day, 23, 30, tzinfo=UTC) for day in (1, 2, 3, 4)])
    await seed(client, hub_id, [datetime(2026, 11, 2, 8, tzinfo=UTC)], end="not_found")
    other = await create_hub(client, token, "Other")
    await seed(client, other["id"], [datetime(2026, 11, 2, 8, tzinfo=UTC)])

    period = await read(client, hub_id, auth_header(token), **{"from": "2026-11-02", "to": "2026-11-03"})
    not_found = await read(client, hub_id, auth_header(token), end="not_found")
    both = await read(client, hub_id, auth_header(token), end="answered", **{"from": "2026-11-03"})

    assert [r["asked_on"] for r in period["records"]] == ["2026-11-03", "2026-11-02", "2026-11-02"]
    assert period["total"] == 3
    assert [(r["end"], r["reason"]) for r in not_found["records"]] == [("not_found", "unrelated")]
    assert [r["asked_on"] for r in both["records"]] == ["2026-11-04", "2026-11-03"]
    wrong_end = await client.get(RECORDS.format(hub_id), headers=auth_header(token), params={"end": "x"})
    assert wrong_end.status_code == 422


async def test_only_a_hub_administrator_of_the_hub_reads_its_records(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    await ask(client, token, session_id, "handbook", ["The handbook says so [1]."])
    other_hub = await create_hub(client, token, "Other")
    other_admin = await add_user(client, "other-admin@example.com")
    await add_member(client, token, other_hub["id"], other_admin["id"], "admin")
    editor = await add_user(client, "editor@example.com")
    viewer = await add_user(client, "viewer@example.com")
    stranger = await add_user(client, "stranger@example.com")
    system_outsider = await add_system_administrator(client, "system-outsider@example.com")
    for user, role in ((editor, "editor"), (viewer, "viewer")):
        await add_member(client, token, hub_id, user["id"], role)

    answers = {}
    for user in (other_admin, editor, viewer, stranger, system_outsider):
        response = await client.get(RECORDS.format(hub_id), headers=await signed_in(client, user))
        answers[user["email"]] = (response.status_code, response.json()["detail"])

    # The hub administrator is the first system administrator, who made the hub.
    assert (await read(client, hub_id, auth_header(token)))["total"] == 1
    assert answers == {
        "other-admin@example.com": (403, "Hub access required"),
        "editor@example.com": (403, "Insufficient hub role"),
        "viewer@example.com": (403, "Insufficient hub role"),
        "stranger@example.com": (403, "Hub access required"),
        "system-outsider@example.com": (403, "Hub access required"),
    }
    assert (await client.get(RECORDS.format(hub_id))).status_code == 401


async def test_the_records_are_read_in_a_hub_without_its_embedding_model_and_in_an_archived_hub(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    await ask(client, token, session_id, "handbook", ["The handbook says so [1]."])

    client.providers.unregister("local", "fake-embedding")
    assert (await client.get(f"/hubs/{hub_id}", headers=auth_header(token))).json()["without_embedding_model"] is True
    assert (await read(client, hub_id, auth_header(token)))["total"] == 1
    client.providers.restore()

    assert (await archive(client, token, hub_id)).status_code == 200
    assert (await read(client, hub_id, auth_header(token)))["total"] == 1


async def test_each_page_read_is_one_question_records_viewed_event_with_the_actor_and_the_hub(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    await ask(client, token, session_id, "handbook", ["The handbook says so [1]."])

    await read(client, hub_id, auth_header(token))
    await read(client, hub_id, auth_header(token), end="answered", page=2, **{"from": "2026-11-01", "to": "2026-11-30"})

    events = await security_events(client, type="question_records_viewed")
    assert [(e["actor"]["email"], e["hub"]["id"], e["outcome"]) for e in events] == [
        ("asker@example.com", hub_id, "success"),
        ("asker@example.com", hub_id, "success"),
    ]
    assert events[0]["details"] == {"end": "answered", "from": "2026-11-01", "to": "2026-11-30", "page": 2}
    assert events[1]["details"] == {"page": 1}
    assert "handbook" not in str(events)
