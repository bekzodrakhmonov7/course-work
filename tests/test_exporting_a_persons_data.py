"""A person downloads, in one JSON file, the personal data the wiki holds about them: their account, their memberships,
their chat sessions with their messages, the question records of the questions they asked, and the versions they
saved, as references (their ids, never their text). Nothing of another person is in it. A system administrator exports
another person's account, memberships and versions, never their chat sessions nor question records; nobody else
exports another's data. Each export is a security event.
"""

import json

from tests.api import WikiClient, security_events, token_of
from tests.hubs import remove_member
from tests.personal_data import EMAIL, NAME, a_person_with_data


async def export(client: WikiClient, headers: dict, user_id: str):
    return await client.get(f"/users/{user_id}/personal-data", headers=headers)


async def test_a_persons_export_holds_their_account_memberships_chats_records_and_versions(client: WikiClient):
    world = await a_person_with_data(client)

    response = await export(client, world.headers["alice"], world.person["id"])

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/json"
    assert "attachment" in response.headers["content-disposition"]
    data = json.loads(response.content)
    assert (data["account"]["id"], data["account"]["email"], data["account"]["full_name"]) == (
        world.person["id"],
        EMAIL,
        NAME,
    )
    assert [(m["hub_id"], m["hub_name"], m["role"]) for m in data["memberships"]] == [(world.hub, "Handbook", "editor")]
    [chat] = data["chat_sessions"]
    assert chat["hub_id"] == world.hub
    assert [(m["role"], m["content"]) for m in chat["messages"]] == [
        ("user", "When is tea, says alice?"),
        ("assistant", "Answer."),
    ]
    [record] = data["question_records"]
    assert (record["hub_id"], record["session_id"], record["question"], record["answer"]) == (
        world.hub,
        chat["id"],
        "When is tea, says alice?",
        "Answer [1].",
    )
    # What the answer was built from: the sentences removed, how the sentences given fitted and how each was given,
    # chosen or as a neighbour, and the reranking and checking models; the evaluation reads them here. The quotes are
    # the documentation's text, not the person's.
    assert "quotes" not in record
    assert record["removed"] == []
    assert len(record["reranking_scores"]) >= 1
    assert record["given_as"] == ["chosen"] * len(record["reranking_scores"])
    assert record["reranking_model"] and record["checking_model"]
    assert (record["from_memory"], record["model_answer"], record["answer_cut"]) == (False, None, False)
    assert [(v["page_id"], v["hub_id"], v["version_number"]) for v in data["page_versions"]] == [
        (world.page, world.hub, 1)
    ]
    assert data["attachment_versions"] == []
    # References only: no version's text.
    assert "At ten." not in response.text


async def test_nothing_of_another_person_is_in_the_export(client: WikiClient):
    world = await a_person_with_data(client)

    text = (await export(client, world.headers["alice"], world.person["id"])).text

    for theirs in ("Bob Brown", "bob@example.com", "says bob", "root@example.com", "At eleven."):
        assert theirs not in text


async def test_a_person_no_longer_a_member_still_gets_what_they_asked_and_saved_in_the_hub(client: WikiClient):
    world = await a_person_with_data(client)
    assert (await remove_member(client, token_of(world.headers["root"]), world.hub, world.person["id"])).is_success

    data = (await export(client, world.headers["alice"], world.person["id"])).json()

    assert data["memberships"] == []
    assert [r["question"] for r in data["question_records"]] == ["When is tea, says alice?"]
    assert [v["version_number"] for v in data["page_versions"]] == [1]
    assert len(data["chat_sessions"]) == 1


async def test_each_export_is_a_security_event(client: WikiClient):
    world = await a_person_with_data(client)

    await export(client, world.headers["alice"], world.person["id"])

    [event] = await security_events(client, type="personal_data_exported")
    assert (event["outcome"], event["object_type"], event["object_id"]) == ("success", "user", world.person["id"])
    assert event["actor"]["id"] == world.person["id"]


async def test_a_system_administrators_export_of_another_holds_no_chat_session_nor_question_record(client: WikiClient):
    world = await a_person_with_data(client)

    response = await export(client, world.headers["root"], world.person["id"])

    assert response.status_code == 200, response.text
    data = response.json()
    assert data["account"]["email"] == EMAIL
    assert [(m["hub_id"], m["role"]) for m in data["memberships"]] == [(world.hub, "editor")]
    assert [(v["page_id"], v["version_number"]) for v in data["page_versions"]] == [(world.page, 1)]
    assert "chat_sessions" not in data and "question_records" not in data
    assert data["not_included"] == "Chat sessions and question records are exported only by the person themselves."
    assert "says alice" not in response.text
    [event] = await security_events(client, type="personal_data_exported")
    assert (event["actor"]["email"], event["object_id"]) == ("root@example.com", world.person["id"])


async def test_another_member_may_not_export_a_persons_data(client: WikiClient):
    world = await a_person_with_data(client)

    assert (await export(client, world.headers["bob"], world.person["id"])).status_code == 403
    assert await security_events(client, type="personal_data_exported") == []


async def test_a_client_that_is_not_signed_in_is_refused(client: WikiClient):
    world = await a_person_with_data(client)
    client.cookies.clear()

    assert (await export(client, {}, world.person["id"])).status_code == 401
