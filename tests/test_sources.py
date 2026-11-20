"""A source keeps the version its passage came from, so that what the answer was built from can be shown as it was
(GLOSSARY "Source", "Version").

Questions are asked over HTTP with a fake answering model that names every passage it is given.
"""

from tests.api import WikiClient, add_first_system_administrator, auth_header, login, run_the_worker
from tests.test_chat import NAMING_EVERY_PASSAGE, add_indexed_page, ask, sse_events, sources_of, start_session
from tests.test_question_records import PDF


async def test_a_source_carries_the_version_its_passage_came_from_for_a_page_and_an_attachment(client: WikiClient):
    await add_first_system_administrator(client, "asker@example.com")
    token = await login(client, "asker@example.com")
    hub_id, page_id = await add_indexed_page(client, token, "Zoo", "zebra crossing")
    page_url = f"/hubs/{hub_id}/pages/{page_id}"
    edited = await client.patch(page_url, headers=auth_header(token), json={"content": "zebra crossing again"})
    assert edited.status_code == 200, edited.text
    uploaded = await client.post(f"{page_url}/attachments", headers=auth_header(token), files={"file": ("z.pdf", PDF)})
    assert uploaded.status_code == 201, uploaded.text
    await run_the_worker(client)
    session_id = await start_session(client, token, hub_id)

    client.providers.local.answering.answer = NAMING_EVERY_PASSAGE
    resp = await ask(client, token, session_id, "zebra")

    by_text = {"zebra crossing again": 2, "zebra stripes": 1}
    streamed = {s["content"]: s["version"] for s in sources_of(sse_events(resp.text)) if s["content"] in by_text}
    assert streamed == by_text
    detail = (await client.get(f"/chat/sessions/{session_id}", headers=auth_header(token))).json()
    read_back = {s["content"]: s["version"] for s in detail["messages"][1]["sources"] if s["content"] in by_text}
    assert read_back == by_text
