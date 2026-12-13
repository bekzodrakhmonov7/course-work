"""A source keeps the version its passage came from, so that what the answer was built from can be shown as it was
(GLOSSARY "Source", "Version").

Questions are asked over HTTP with a fake answering model that names every passage it is given.
"""

from sqlalchemy import select

from course_work.models import ChatMessage, ChatMessageRole
from tests.api import WikiClient, add_first_system_administrator, auth_header, login, run_the_worker
from tests.chat import NAMING_EVERY_PASSAGE, add_indexed_page, ask, sources_of, sse_events, start_session
from tests.question_records import ZEBRA_PDF


async def test_a_source_carries_the_version_its_passage_came_from_for_a_page_and_an_attachment(client: WikiClient):
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, page_id = await add_indexed_page(client, token, "Zoo", "zebra crossing")
    page_url = f"/hubs/{hub_id}/pages/{page_id}"
    edited = await client.patch(page_url, headers=auth_header(token), json={"content": "zebra crossing again"})
    assert edited.status_code == 200, edited.text
    uploaded = await client.post(f"{page_url}/attachments", headers=auth_header(token), files={"file": ("z.pdf", ZEBRA_PDF)})
    assert uploaded.status_code == 201, uploaded.text
    await run_the_worker(client)
    session_id = await start_session(client, token, hub_id)

    client.providers.local.answering.answer = NAMING_EVERY_PASSAGE
    resp = await ask(client, token, session_id, "zebra")

    by_text = {"zebra crossing again": 2, "zebra stripes": 1}
    streamed = {s["content"]: s["version"] for s in sources_of(sse_events(resp.text)) if s["content"] in by_text}
    assert streamed == by_text
    served = await read_back(client, token, session_id)
    assert {s["content"]: s["version"] for s in served if s["content"] in by_text} == by_text


async def read_back(client: WikiClient, token: str, session_id: str) -> list[dict]:
    """The quotes of the session's last answer, or the sources of one stored before answers were built from quotes, as
    reading the chat session back serves them."""
    answer = (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))).json()["messages"][-1]
    if answer["parts"] is None:
        return answer["sources"]
    return [quote for part in answer["parts"] for quote in part["quotes"]]


async def test_a_page_source_is_outdated_once_a_newer_version_of_its_page_is_current(client: WikiClient):
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, page_id = await add_indexed_page(client, token, "Zoo", "zebra crossing")
    session_id = await start_session(client, token, hub_id)
    client.providers.local.answering.answer = ["Zebras cross [1]"]
    resp = await ask(client, token, session_id, "zebra")
    assert [(s["content"], s["outdated"]) for s in sources_of(sse_events(resp.text))] == [("zebra crossing", False)]
    assert [s["outdated"] for s in await read_back(client, token, session_id)] == [False]

    edited = await client.patch(
        f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token), json={"content": "zebra crossing closed"}
    )
    assert edited.status_code == 200, edited.text
    await run_the_worker(client)

    served = await read_back(client, token, session_id)
    assert [(s["content"], s["version"], s["outdated"]) for s in served] == [("zebra crossing", 1, True)]


async def test_an_attachment_source_is_outdated_once_a_newer_version_of_its_attachment_is_current(client: WikiClient):
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, page_id = await add_indexed_page(client, token, "Zoo", "lions")
    attachments = f"/hubs/{hub_id}/pages/{page_id}/attachments"
    uploaded = await client.post(attachments, headers=auth_header(token), files={"file": ("z.pdf", ZEBRA_PDF)})
    assert uploaded.status_code == 201, uploaded.text
    await run_the_worker(client)
    session_id = await start_session(client, token, hub_id)
    client.providers.local.answering.answer = NAMING_EVERY_PASSAGE
    await ask(client, token, session_id, "zebra stripes")

    newer = b"%PDF-1.4\n|zebra spots"
    uploaded = await client.post(attachments, headers=auth_header(token), files={"file": ("z.pdf", newer)})
    assert uploaded.status_code == 201, uploaded.text
    await run_the_worker(client)

    served = {s["content"]: (s["version"], s["outdated"]) for s in await read_back(client, token, session_id)}
    assert served["zebra stripes"] == (1, True)
    assert served["lions"] == (1, False)


async def test_a_source_stored_without_a_version_is_not_outdated(client: WikiClient):
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, page_id = await add_indexed_page(client, token, "Zoo", "zebra crossing")
    session_id = await start_session(client, token, hub_id)
    client.providers.local.answering.answer = ["Zebras cross [1]"]
    await ask(client, token, session_id, "zebra")
    async with client.sessions() as db:
        answer = await db.scalar(select(ChatMessage).where(ChatMessage.role == ChatMessageRole.assistant))
        # As an answer stored before sources kept their version, and before answers were built from quotes.
        before = ("version_id", "version", "number")
        answer.sources = [{k: v for k, v in q.items() if k not in before} for p in answer.parts for q in p["quotes"]]
        answer.parts = None
        await db.commit()
    edited = await client.patch(
        f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token), json={"content": "zebra crossing closed"}
    )
    assert edited.status_code == 200, edited.text
    await run_the_worker(client)

    assert [(s["version"], s["outdated"]) for s in await read_back(client, token, session_id)] == [(None, False)]


async def test_a_page_source_is_gone_as_page_once_its_page_is_deleted_and_not_once_restored(client: WikiClient):
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, page_id = await add_indexed_page(client, token, "Zoo", "zebra crossing")
    session_id = await start_session(client, token, hub_id)
    client.providers.local.answering.answer = ["Zebras cross [1]"]
    resp = await ask(client, token, session_id, "zebra")
    assert [s["gone"] for s in sources_of(sse_events(resp.text))] == [None]

    deleted = await client.delete(f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token))
    assert deleted.status_code == 204, deleted.text
    served = await read_back(client, token, session_id)
    assert [(s["content"], s["gone"]) for s in served] == [("zebra crossing", "page")]

    restored = await client.post(f"/hubs/{hub_id}/deleted-pages/{page_id}/restore", headers=auth_header(token))
    assert restored.status_code == 200, restored.text
    assert [s["gone"] for s in await read_back(client, token, session_id)] == [None]


async def test_an_attachment_source_is_gone_as_attachment_once_deleted_and_as_page_once_its_page_is(client: WikiClient):
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, page_id = await add_indexed_page(client, token, "Zoo", "lions")
    attachments = f"/hubs/{hub_id}/pages/{page_id}/attachments"
    first = await client.post(attachments, headers=auth_header(token), files={"file": ("z.pdf", ZEBRA_PDF)})
    assert first.status_code == 201, first.text
    whale = b"%PDF-1.4\n|whale song"
    second = await client.post(attachments, headers=auth_header(token), files={"file": ("w.pdf", whale)})
    assert second.status_code == 201, second.text
    await run_the_worker(client)
    session_id = await start_session(client, token, hub_id)
    client.providers.local.answering.answer = NAMING_EVERY_PASSAGE
    await ask(client, token, session_id, "zebra stripes whale song")
    named = {"lions", "zebra stripes", "whale song"}
    gone = lambda served: {s["content"]: s["gone"] for s in served if s["content"] in named}  # noqa: E731
    assert gone(await read_back(client, token, session_id)) == dict.fromkeys(named)

    removed = await client.delete(f"{attachments}/{first.json()['id']}", headers=auth_header(token))
    assert removed.status_code == 204, removed.text
    served = gone(await read_back(client, token, session_id))
    assert served == {"lions": None, "zebra stripes": "attachment", "whale song": None}

    deleted = await client.delete(f"/hubs/{hub_id}/pages/{page_id}", headers=auth_header(token))
    assert deleted.status_code == 204, deleted.text
    # A deleted page goes first, also for its attachment deleted before it.
    assert gone(await read_back(client, token, session_id)) == dict.fromkeys(named, "page")


async def test_the_streamed_sources_are_outdated_and_gone_as_they_are_once_the_answer_is_complete(client: WikiClient):
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, page_id = await add_indexed_page(client, token, "Zoo", "zebra crossing")
    page_url = f"/hubs/{hub_id}/pages/{page_id}"
    uploaded = await client.post(f"{page_url}/attachments", headers=auth_header(token), files={"file": ("z.pdf", ZEBRA_PDF)})
    assert uploaded.status_code == 201, uploaded.text
    await run_the_worker(client)
    session_id = await start_session(client, token, hub_id)

    async def change_the_page_and_delete_the_attachment():
        edited = await client.patch(page_url, headers=auth_header(token), json={"content": "zebra crossing closed"})
        assert edited.status_code == 200, edited.text
        await run_the_worker(client)
        removed = await client.delete(f"{page_url}/attachments/{uploaded.json()['id']}", headers=auth_header(token))
        assert removed.status_code == 204, removed.text

    # Both happen while the answer arrives, after its passages were found. The page's sentence is quote number 1; in
    # the order of reading the attachment's first passage, the file's first line, is 2 and "zebra stripes" is 3.
    client.providers.local.answering.answer = ["Zebras ", change_the_page_and_delete_the_attachment, "[1][3]"]
    resp = await ask(client, token, session_id, "zebra crossing stripes")

    streamed = {s["content"]: (s["outdated"], s["gone"]) for s in sources_of(sse_events(resp.text))}
    assert streamed == {"zebra crossing": (True, None), "zebra stripes": (False, "attachment")}
