"""Before a user's first question anywhere in the wiki they are shown the AI notice and acknowledge it, once for the
whole wiki; until then the server refuses their questions, and nothing else (GLOSSARY "AI notice").

The notice and the questions over HTTP with a fake answering model; the acknowledgments, which have no screen, read
from the database.
"""

from datetime import timedelta
from uuid import UUID

import pytest
from sqlalchemy import select

from course_work.models import AiNoticeAcknowledgment
from course_work.services import ai_notice
from tests.api import WikiClient, add_first_system_administrator, add_user, auth_header, login, run_the_worker, time_passes
from tests.hubs import add_member
from tests.test_chat import add_indexed_page, ask, sse_events, start_session
from tests.test_question_records import records

NOTICE = "/ai-notice"
# A version past the notice's, as if its wording were changed.
NEXT = ai_notice.VERSION + 1
ACKNOWLEDGE = "/ai-notice/acknowledgments"
PERIOD = "/admin/question-records-period"


async def acknowledge(client: WikiClient, token: str):
    """Press "I understand" on the notice as the caller is shown it now."""
    shown = (await client.get(NOTICE, headers=auth_header(token))).json()
    return await client.post(
        ACKNOWLEDGE, json={"version": shown["version"], "kept_days": shown["kept_days"]}, headers=auth_header(token)
    )


async def acknowledgments(client: WikiClient) -> list[AiNoticeAcknowledgment]:
    async with client.sessions() as db:
        return list(await db.scalars(select(AiNoticeAcknowledgment).order_by(AiNoticeAcknowledgment.acknowledged_at)))


async def viewer_in_a_hub(client: WikiClient, *, acknowledged: bool) -> tuple[str, str, dict, str]:
    """A hub with a page, and a viewer of it who acknowledged the notice when added or never did: the hub, the root's
    token, the viewer and their token."""
    await add_first_system_administrator(client, "root@example.com")
    root = await login(client, "root@example.com")
    hub_id, _ = await add_indexed_page(client, root, "Handbook", "handbook text")
    viewer = await add_user(client, "viewer@example.com", acknowledged=acknowledged)
    await add_member(client, root, hub_id, viewer["id"], "viewer")
    return hub_id, root, viewer, await login(client, "viewer@example.com")


async def test_a_question_of_a_user_who_never_acknowledged_the_notice_is_refused_and_leaves_no_record(
    client: WikiClient,
):
    hub_id, _, _, token = await viewer_in_a_hub(client, acknowledged=False)
    session_id = await start_session(client, token, hub_id)

    refused = await ask(client, token, session_id, "handbook text")

    assert refused.status_code == 403, refused.text
    assert refused.json()["code"] == "ai_notice_not_acknowledged"
    assert await records(client) == []
    # Nor is the question kept in the chat session.
    read = await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))
    assert read.json()["messages"] == []


async def test_the_notice_is_read_with_its_text_the_period_in_force_and_whether_the_caller_acknowledged_it(
    client: WikiClient,
):
    _, root, _, token = await viewer_in_a_hub(client, acknowledged=False)
    changed = await client.put(PERIOD, json={"kept_days": 30}, headers=auth_header(root))
    assert changed.status_code == 200, changed.text

    read = await client.get(NOTICE, headers=auth_header(token))

    assert read.status_code == 200, read.text
    notice = read.json()
    assert (notice["version"], notice["kept_days"], notice["acknowledged"]) == (3, 30, False)
    assert notice["title"] == "Before you ask"
    assert notice["points"] == [
        "Answers are written by an AI from this hub's pages. They can be wrong or miss something. Before you act on "
        "anything important, open the source under the answer or ask a person.",
        "Every question and its answer are kept as a record for 30 days, even if you delete the chat.",
        "The hub's administrators may read questions and answers to improve the documentation, and its editors the "
        "questions that went unanswered; your name is never shown beside a question. System administrators see only "
        "how many questions you asked and how many tokens their answers used.",
        "Records are used to improve the documentation and the assistant, never to judge you.",
        "Do not put anything personal in a question.",
    ]
    assert (await client.get(NOTICE)).status_code == 401


async def test_acknowledging_records_who_when_and_which_notice_and_the_next_question_is_answered(client: WikiClient):
    hub_id, _, newcomer, token = await viewer_in_a_hub(client, acknowledged=False)
    session_id = await start_session(client, token, hub_id)
    acknowledged_at = client.clock()

    acknowledged = await acknowledge(client, token)

    assert acknowledged.status_code == 201, acknowledged.text
    assert (await client.get(NOTICE, headers=auth_header(token))).json()["acknowledged"] is True
    [acknowledgment] = [a for a in await acknowledgments(client) if a.user_id == UUID(newcomer["id"])]
    assert (acknowledgment.acknowledged_at, acknowledgment.version, acknowledgment.kept_days) == (
        acknowledged_at,
        ai_notice.VERSION,
        365,
    )
    answered = await ask(client, token, session_id, "handbook text")
    assert [e["type"] for e in sse_events(answered.text)] == ["token", "sources", "done"]
    assert [r.question for r in await records(client)] == ["handbook text"]


async def test_one_acknowledgment_lets_the_user_ask_in_every_hub_and_chat_session(client: WikiClient):
    hub_id, root, newcomer, token = await viewer_in_a_hub(client, acknowledged=False)
    other_hub_id, _ = await add_indexed_page(client, root, "Benefits", "benefits text")
    await add_member(client, root, other_hub_id, newcomer["id"], "viewer")
    assert (await acknowledge(client, token)).status_code == 201

    for hub, question in ((hub_id, "handbook text"), (other_hub_id, "benefits text"), (hub_id, "handbook again")):
        answered = await ask(client, token, await start_session(client, token, hub), question)
        assert [e["type"] for e in sse_events(answered.text)] == ["token", "sources", "done"]

    assert [r.question for r in await records(client)] == ["handbook text", "benefits text", "handbook again"]
    assert len([a for a in await acknowledgments(client) if a.user_id == UUID(newcomer["id"])]) == 1


async def test_without_an_acknowledgment_the_user_reads_pages_and_starts_reads_renames_and_deletes_chat_sessions(
    client: WikiClient,
):
    hub_id, _, _, token = await viewer_in_a_hub(client, acknowledged=False)
    pages = await client.get(f"/hubs/{hub_id}/pages", headers=auth_header(token))
    assert pages.status_code == 200, pages.text
    page_id = pages.json()[0]["id"]
    assert (await client.get(f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token))).status_code == 200

    session_id = await start_session(client, token, hub_id, "Mine")
    path = f"/chat/sessions/{session_id}"

    assert (await client.get(path, headers=auth_header(token))).status_code == 200
    listed = await client.get("/chat/sessions", params={"hub_id": hub_id}, headers=auth_header(token))
    assert [s["id"] for s in listed.json()] == [session_id]
    renamed = await client.patch(path, json={"title": "Renamed"}, headers=auth_header(token))
    assert renamed.status_code == 200, renamed.text
    assert (await client.delete(path, headers=auth_header(token))).status_code == 204


async def test_an_acknowledgment_is_never_changed_once_written(client: WikiClient):
    hub_id, root, newcomer, token = await viewer_in_a_hub(client, acknowledged=False)
    assert (await acknowledge(client, token)).status_code == 201
    [first] = [a for a in await acknowledgments(client) if a.user_id == UUID(newcomer["id"])]
    written = (first.id, first.acknowledged_at, first.version, first.kept_days)

    # Asking, a new period, acknowledging again, deleting the chat session and being deactivated leave it as it was.
    await time_passes(client, days=1)
    session_id = await start_session(client, token, hub_id)
    await ask(client, token, session_id, "handbook text")
    await client.put(PERIOD, json={"kept_days": 30}, headers=auth_header(root))
    assert (await acknowledge(client, token)).status_code == 201
    assert (await client.delete(f"/chat/sessions/{session_id}", headers=auth_header(token))).status_code == 204
    deactivated = await client.patch(f"/users/{newcomer['id']}", headers=auth_header(root), json={"is_active": False})
    assert deactivated.status_code == 200, deactivated.text

    first, second = [a for a in await acknowledgments(client) if a.user_id == UUID(newcomer["id"])]
    assert (first.id, first.acknowledged_at, first.version, first.kept_days) == written
    later = (written[1] + timedelta(days=1), ai_notice.VERSION, 30)
    assert (second.acknowledged_at, second.version, second.kept_days) == later


async def test_after_the_period_is_changed_a_user_who_acknowledged_before_is_refused_until_they_acknowledge_again(
    client: WikiClient,
):
    hub_id, root, _, token = await viewer_in_a_hub(client, acknowledged=False)
    assert (await acknowledge(client, token)).status_code == 201
    session_id = await start_session(client, token, hub_id)
    assert (await client.put(PERIOD, json={"kept_days": 30}, headers=auth_header(root))).status_code == 200

    refused = await ask(client, token, session_id, "handbook text")

    assert refused.status_code == 403, refused.text
    assert refused.json()["code"] == "ai_notice_not_acknowledged"
    assert await records(client) == []
    notice = (await client.get(NOTICE, headers=auth_header(token))).json()
    assert (notice["kept_days"], notice["acknowledged"]) == (30, False)
    assert "kept as a record for 30 days" in notice["points"][1]

    client.clock.pass_(minutes=1)
    assert (await acknowledge(client, token)).status_code == 201
    answered = await ask(client, token, session_id, "handbook text")
    assert [e["type"] for e in sse_events(answered.text)] == ["token", "sources", "done"]
    assert [r.question for r in await records(client)] == ["handbook text"]


async def test_a_period_changed_back_asks_again_who_was_last_told_another(client: WikiClient):
    hub_id, root, _, token = await viewer_in_a_hub(client, acknowledged=False)
    assert (await acknowledge(client, token)).status_code == 201
    await client.put(PERIOD, json={"kept_days": 30}, headers=auth_header(root))
    client.clock.pass_(minutes=1)
    assert (await acknowledge(client, token)).status_code == 201
    await client.put(PERIOD, json={"kept_days": 365}, headers=auth_header(root))

    refused = await ask(client, token, await start_session(client, token, hub_id), "handbook text")

    assert refused.status_code == 403, refused.text
    assert refused.json()["code"] == "ai_notice_not_acknowledged"


async def test_a_user_who_acknowledged_the_former_180_days_is_shown_365_days_and_refused_until_they_acknowledge_again(
    client: WikiClient,
):
    hub_id, _, viewer, token = await viewer_in_a_hub(client, acknowledged=False)
    # An acknowledgment made before the period in force with none set became 365 days.
    async with client.sessions() as db:
        db.add(
            AiNoticeAcknowledgment(
                user_id=UUID(viewer["id"]), acknowledged_at=client.clock(), version=ai_notice.VERSION, kept_days=180
            )
        )
        await db.commit()
    session_id = await start_session(client, token, hub_id)

    refused = await ask(client, token, session_id, "handbook text")

    assert refused.status_code == 403, refused.text
    assert refused.json()["code"] == "ai_notice_not_acknowledged"
    notice = (await client.get(NOTICE, headers=auth_header(token))).json()
    assert (notice["kept_days"], notice["acknowledged"]) == (365, False)
    assert "kept as a record for 365 days" in notice["points"][1]

    client.clock.pass_(minutes=1)
    assert (await acknowledge(client, token)).status_code == 201
    answered = await ask(client, token, session_id, "handbook text")
    assert [e["type"] for e in sse_events(answered.text)] == ["token", "sources", "done"]


async def test_after_the_notice_version_is_raised_a_user_who_acknowledged_before_is_refused_until_they_acknowledge_again(
    client: WikiClient, monkeypatch
):
    hub_id, _, _, token = await viewer_in_a_hub(client, acknowledged=False)
    assert (await acknowledge(client, token)).status_code == 201
    session_id = await start_session(client, token, hub_id)
    monkeypatch.setattr(ai_notice, "VERSION", NEXT)

    refused = await ask(client, token, session_id, "handbook text")

    assert refused.status_code == 403, refused.text
    assert refused.json()["code"] == "ai_notice_not_acknowledged"
    notice = (await client.get(NOTICE, headers=auth_header(token))).json()
    assert (notice["version"], notice["acknowledged"]) == (NEXT, False)

    client.clock.pass_(minutes=1)
    assert (await acknowledge(client, token)).status_code == 201
    answered = await ask(client, token, session_id, "handbook text")
    assert [e["type"] for e in sse_events(answered.text)] == ["token", "sources", "done"]


@pytest.mark.parametrize(
    "shown",
    [
        {"version": ai_notice.VERSION, "kept_days": 30},
        {"version": NEXT, "kept_days": 365},
        {"version": ai_notice.VERSION, "kept_days": 365},
    ],
)
async def test_acknowledging_a_notice_no_longer_current_is_refused_and_records_nothing(
    client: WikiClient, monkeypatch, shown: dict
):
    _, root, newcomer, token = await viewer_in_a_hub(client, acknowledged=False)
    await client.put(PERIOD, json={"kept_days": 30}, headers=auth_header(root))
    monkeypatch.setattr(ai_notice, "VERSION", NEXT)

    refused = await client.post(ACKNOWLEDGE, json=shown, headers=auth_header(token))

    assert refused.status_code == 409, refused.text
    assert refused.json()["code"] == "ai_notice_changed"
    assert [a for a in await acknowledgments(client) if a.user_id == UUID(newcomer["id"])] == []
    assert (await client.get(NOTICE, headers=auth_header(token))).json()["acknowledged"] is False


async def test_saving_a_page_or_adding_an_attachment_asks_nobody_again(client: WikiClient):
    hub_id, root, _, token = await viewer_in_a_hub(client, acknowledged=False)
    assert (await acknowledge(client, token)).status_code == 201
    page_id = (await client.get(f"/hubs/{hub_id}/pages", headers=auth_header(root))).json()[0]["id"]
    await time_passes(client, days=1)

    saved = await client.patch(
        f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(root), json={"content": "handbook text, revised"}
    )
    assert saved.status_code == 200, saved.text
    uploaded = await client.post(
        f"/hubs/{hub_id}/pages/{page_id}/attachments",
        headers=auth_header(root),
        files={"file": ("notes.txt", b"handbook notes")},
    )
    assert uploaded.status_code == 201, uploaded.text
    await run_the_worker(client)

    assert (await client.get(NOTICE, headers=auth_header(token))).json()["acknowledged"] is True
    answered = await ask(client, token, await start_session(client, token, hub_id), "handbook text")
    assert [e["type"] for e in sse_events(answered.text)] == ["token", "sources", "done"]
