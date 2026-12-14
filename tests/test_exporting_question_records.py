"""A hub's administrators export its question records as CSV or JSON: every record of the hub still kept, newest
first, with the fields of the screen and no more, never who asked, the chat session or a time of day (GLOSSARY
"Question record"). Each export is one security event that names the format.
"""

import csv
import io
import json
import uuid
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select

from course_work.models import QuestionRecord, User
from tests.answers import ask_writing, handbook
from tests.api import WikiClient, add_system_administrator, add_user, auth_header, security_events, signed_in
from tests.chat import start_session
from tests.hubs import add_member, archive, create_hub
from tests.question_records import seed

EXPORT = "/hubs/{}/question-records/export"
FIELDS = [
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
    "answer_cut",
]


async def export(client: WikiClient, hub_id: str, headers: dict, format: str):
    response = await client.get(EXPORT.format(hub_id), headers=headers, params={"format": format})
    assert response.status_code == 200, response.text
    return response


def rows(response) -> list[dict]:
    assert response.content.startswith(b"\xef\xbb\xbf")
    return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))


async def test_each_hubs_export_holds_exactly_its_own_records_newest_first_in_both_formats(client: WikiClient):
    token, hub_id, _ = await handbook(client)
    other = await create_hub(client, token, "Other")
    await seed(client, hub_id, [datetime(2026, 11, day, 9, tzinfo=UTC) for day in (1, 3, 2)])
    await seed(client, other["id"], [datetime(2026, 11, 5, 9, tzinfo=UTC)])

    mine_json = (await export(client, hub_id, auth_header(token), "json")).json()
    mine_csv = rows(await export(client, hub_id, auth_header(token), "csv"))
    theirs_json = (await export(client, other["id"], auth_header(token), "json")).json()
    theirs_csv = rows(await export(client, other["id"], auth_header(token), "csv"))

    assert [r["asked_on"] for r in mine_json] == ["2026-11-03", "2026-11-02", "2026-11-01"]
    assert [r["asked_on"] for r in mine_csv] == ["2026-11-03", "2026-11-02", "2026-11-01"]
    assert [r["id"] for r in mine_csv] == [r["id"] for r in mine_json]
    assert [r["asked_on"] for r in theirs_json] == ["2026-11-05"]
    assert [r["id"] for r in theirs_csv] == [r["id"] for r in theirs_json]


async def test_a_record_past_its_period_is_neither_exported_nor_listed_before_the_worker_removes_it(client: WikiClient):
    token, hub_id, _ = await handbook(client)
    # Kept a year: the first until 1 November 2026, before the clock's 17 November; the second until next year.
    await seed(client, hub_id, [datetime(2025, 11, 1, 9, tzinfo=UTC), datetime(2026, 11, 1, 9, tzinfo=UTC)])

    exported = (await export(client, hub_id, auth_header(token), "json")).json()
    listed = (await client.get(f"/hubs/{hub_id}/question-records", headers=auth_header(token))).json()

    assert [r["asked_on"] for r in exported] == ["2026-11-01"]
    assert [r["asked_on"] for r in rows(await export(client, hub_id, auth_header(token), "csv"))] == ["2026-11-01"]
    assert ([r["asked_on"] for r in listed["records"]], listed["total"]) == (["2026-11-01"], 1)


async def test_the_export_has_the_fields_of_the_screen_and_no_asker_session_nor_time_of_day(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "Ką sako handbook?", ["The handbook says so [1]."])

    [as_json] = (await export(client, hub_id, auth_header(token), "json")).json()
    [as_csv] = rows(await export(client, hub_id, auth_header(token), "csv"))

    assert list(as_json) == FIELDS
    assert list(as_csv) == FIELDS
    for record in (as_json, as_csv):
        assert "T" not in record["asked_on"] and ":" not in record["asked_on"]
        assert session_id not in str(record)
    assert as_csv["question"] == as_json["question"] == "Ką sako handbook?"
    assert json.loads(as_csv["found"]) == as_json["found"]
    assert json.loads(as_csv["named"]) == as_json["named"] == [1]
    assert json.loads(as_csv["invented"]) == as_json["invented"] == []
    assert as_csv["total_ms"] == str(as_json["total_ms"])
    # What the answer was built from: the quotes shown, the sentences removed, how the sentences given fitted the
    # question, the reranking and checking models, and whether it was given again from memory.
    assert [(q["number"], q["text"]) for q in as_json["quotes"]] == [(1, "handbook text")]
    assert json.loads(as_csv["quotes"]) == as_json["quotes"]
    assert json.loads(as_csv["removed"]) == as_json["removed"] == []
    assert len(as_json["reranking_scores"]) == 1
    assert json.loads(as_csv["reranking_scores"]) == as_json["reranking_scores"]
    assert as_csv["reranking_model"] == as_json["reranking_model"] == "fake-reranking"
    assert as_csv["checking_model"] == as_json["checking_model"] == "fake-checking"
    assert (as_json["from_memory"], as_csv["from_memory"]) == (False, "False")
    assert (as_json["answer_cut"], as_csv["answer_cut"]) == (False, "False")


async def test_the_export_keeps_each_removed_sentence_with_its_reason_and_probability(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    client.providers.checking.table = {("handbook text", "The handbook says otherwise."): 0.2}
    await ask_writing(client, token, session_id, "handbook", ["The handbook says otherwise [1]. It says [9]."])

    [as_json] = (await export(client, hub_id, auth_header(token), "json")).json()

    assert as_json["removed"] == [
        {"text": "The handbook says otherwise.", "quote_numbers": [1], "reason": "checking", "probability": 0.2}
    ]
    assert as_json["invented"] == [9]


async def test_an_answer_given_again_from_memory_is_exported_so(client: WikiClient):
    token, hub_id, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "handbook", ["The handbook says so [1]."])
    await ask_writing(client, token, await start_session(client, token, hub_id), "handbook", ["Other words [1]."])

    exported = (await export(client, hub_id, auth_header(token), "json")).json()

    assert sorted(r["from_memory"] for r in exported) == [False, True]


async def test_the_download_names_a_file_and_a_wrong_format_is_refused(client: WikiClient):
    token, hub_id, _ = await handbook(client)

    as_csv = await export(client, hub_id, auth_header(token), "csv")
    as_json = await export(client, hub_id, auth_header(token), "json")
    wrong = await client.get(EXPORT.format(hub_id), headers=auth_header(token), params={"format": "xml"})
    missing = await client.get(EXPORT.format(hub_id), headers=auth_header(token))

    assert as_csv.headers["content-disposition"].startswith("attachment; filename=")
    assert as_csv.headers["content-disposition"].endswith('.csv"')
    assert as_csv.headers["content-type"].startswith("text/csv")
    assert as_json.headers["content-disposition"].startswith("attachment; filename=")
    assert as_json.headers["content-disposition"].endswith('.json"')
    assert as_json.json() == []
    assert (wrong.status_code, missing.status_code) == (422, 422)


async def test_only_a_hub_administrator_of_the_hub_exports_its_records(client: WikiClient):
    token, hub_id, _ = await handbook(client)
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
        response = await client.get(EXPORT.format(hub_id), headers=await signed_in(client, user), params={"format": "json"})
        answers[user["email"]] = (response.status_code, response.json()["detail"])

    assert answers == {
        "other-admin@example.com": (403, "Hub access required"),
        "editor@example.com": (403, "Insufficient hub role"),
        "viewer@example.com": (403, "Insufficient hub role"),
        "stranger@example.com": (403, "Hub access required"),
        "system-outsider@example.com": (403, "Hub access required"),
    }
    assert (await client.get(EXPORT.format(hub_id), params={"format": "json"})).status_code == 401
    assert await security_events(client, type="question_records_exported") == []


async def test_the_records_are_exported_in_a_hub_without_its_embedding_model_and_in_an_archived_hub(
    client: WikiClient,
):
    token, hub_id, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "handbook", ["The handbook says so [1]."])

    await client.providers.unregister("local", "fake-embedding")
    assert len((await export(client, hub_id, auth_header(token), "json")).json()) == 1
    await client.providers.restore()

    assert (await archive(client, token, hub_id)).status_code == 200
    assert len(rows(await export(client, hub_id, auth_header(token), "csv"))) == 1


async def test_each_export_is_one_question_records_exported_event_with_the_actor_the_hub_and_the_format(
    client: WikiClient,
):
    token, hub_id, session_id = await handbook(client)
    await ask_writing(client, token, session_id, "handbook", ["The handbook says so [1]."])

    await export(client, hub_id, auth_header(token), "csv")
    await export(client, hub_id, auth_header(token), "json")

    events = await security_events(client, type="question_records_exported")
    assert [(e["actor"]["email"], e["hub"]["id"], e["outcome"], e["details"]) for e in events] == [
        ("asker@example.com", hub_id, "success", {"format": "json"}),
        ("asker@example.com", hub_id, "success", {"format": "csv"}),
    ]
    assert "handbook" not in str(events)


async def test_a_text_a_spreadsheet_would_run_as_a_formula_is_written_after_an_apostrophe_in_csv(client: WikiClient):
    token, hub_id, _ = await handbook(client)
    texts = ['=HYPERLINK("http://x")', "+1+1", "-2+3", "@SUM(A1)", "\tTab", "\rReturn", "Plain - text"]
    async with client.sessions() as db:
        asker = await db.scalar(select(User.id).where(User.email == "asker@example.com"))
        for day, text in enumerate(texts, start=1):
            at = datetime(2026, 11, day, 9, tzinfo=UTC)
            db.add(
                QuestionRecord(
                    asker_id=asker,
                    hub_id=UUID(hub_id),
                    session_id=uuid.uuid4(),
                    question=text,
                    found=[],
                    answer=text,
                    end="answered",
                    asked_at=at,
                    total_ms=1,
                    kept_until=at + timedelta(days=365),
                )
            )
        await db.commit()

    as_json = (await export(client, hub_id, auth_header(token), "json")).json()
    as_csv = rows(await export(client, hub_id, auth_header(token), "csv"))

    assert [r["question"] for r in as_json] == texts[::-1]
    expected = ["'" + t for t in texts[:-1]] + [texts[-1]]
    assert [r["question"] for r in as_csv] == [r["answer"] for r in as_csv] == expected[::-1]


async def test_a_double_quote_in_csv_is_written_doubled_inside_quotes_and_each_row_ends_in_a_carriage_return_and_line_feed(
    client: WikiClient,
):
    token, hub_id, _ = await handbook(client)
    async with client.sessions() as db:
        asker = await db.scalar(select(User.id).where(User.email == "asker@example.com"))
        at = datetime(2026, 11, 1, 9, tzinfo=UTC)
        db.add(
            QuestionRecord(
                asker_id=asker,
                hub_id=UUID(hub_id),
                session_id=uuid.uuid4(),
                question='What does "onboarding" mean?',
                found=[],
                answer="It means joining.",
                end="answered",
                asked_at=at,
                total_ms=1,
                kept_until=at + timedelta(days=365),
            )
        )
        await db.commit()

    text = (await export(client, hub_id, auth_header(token), "csv")).content.decode("utf-8-sig")

    assert '"What does ""onboarding"" mean?"' in text
    assert text.endswith("\r\n")
    assert text.count("\r\n") == text.count("\n") == 2
    assert [r["question"] for r in rows(await export(client, hub_id, auth_header(token), "csv"))] == [
        'What does "onboarding" mean?'
    ]
