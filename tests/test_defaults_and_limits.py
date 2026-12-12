"""A system administrator names the installation's default answering and embedding model and sets the relevance and
checking limits on the administration page (FR-17, docs/adr/0027, GLOSSARY "Installation's default").

A hub that follows the default answering model answers by a new one from its next question; one that chose a model by
name keeps it. When the default embedding model changes, every hub keeps the embedding model it was created with, by
name, and only hubs created afterwards start with the new one: nothing is rebuilt. A default is an on-premises model of
its purpose. A limit is a number from 0 to 1. The reranking and checking models are otherwise the operator's. Each
change is a security event naming the old and new value.

Over the HTTP API, with the fake registry of tests/providers.toml.
"""

import pytest
from sqlalchemy import update

from course_work.models import Hub

from tests.answers import ask_in_hub
from tests.api import add_user, auth_header, login, run_the_worker, security_events, token_of
from tests.hubs import HubOverHttp, create_hub, hub_with_editor
from tests.models import LOCAL_EMBEDDING, change_models, models_of
from tests.question_records import records

DEFAULT = "/admin/default-models"
LIMITS = "/admin/limits"


def models_by_purpose(listed: list[dict]) -> dict[str, list[tuple[str, str, bool, float | None]]]:
    """Each model of the registry as listed, by purpose: (provider, name, default, limit)."""
    by_purpose: dict[str, list] = {}
    for provider in listed:
        for model in provider["models"]:
            by_purpose.setdefault(model["purpose"], []).append(
                (provider["name"], model["name"], model["default"], model["limit"])
            )
    return by_purpose


async def embedding_model_of(client, hub: dict, headers) -> dict:
    """The embedding model of the hub `hub`, as its settings read it."""
    return (await models_of(HubOverHttp(client, hub["id"], headers, headers, headers))).json()["embedding_model"]


async def name_default(client, headers, purpose: str, provider: str, name: str):
    return await client.put(f"{DEFAULT}/{purpose}", headers=headers, json={"provider": provider, "name": name})


async def set_limit(client, headers, which: str, limit):
    return await client.put(f"{LIMITS}/{which}", headers=headers, json={"limit": limit})


# ---------- the default answering model ----------


async def test_a_new_default_answering_model_answers_the_next_question_of_a_following_hub_and_a_hub_by_name_keeps_its_own(
    client,
):
    following = await hub_with_editor(client)
    coffee = await create_hub(client, token_of(following.admin), "Coffee")
    by_name = HubOverHttp(client, coffee["id"], *[following.admin] * 3)
    for hub in (following, by_name):
        await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    await change_models(by_name, answering_model={"provider": "local", "name": "local-answering"})
    await client.providers.register_model("local", "local-answering-2", "answering")

    named = await name_default(client, following.admin, "answering", "local", "local-answering-2")
    await ask_in_hub(client, following, "Following?")
    await ask_in_hub(client, by_name, "By name?")

    assert named.status_code == 200, named.text
    assert [m for m in models_by_purpose(named.json())["answering"] if m[2]] == [
        ("local", "local-answering-2", True, None)
    ]
    assert [(r.question, r.model) for r in await records(client)] == [
        ("Following?", "local-answering-2"),
        ("By name?", "local-answering"),
    ]


@pytest.mark.parametrize(
    "purpose, provider, name, refusal",
    [
        ("answering", "cloud", "cloud-answering", 'The default answering model must be at an on-premises provider'),
        ("embedding", "cloud", "cloud-embedding", 'The default embedding model must be at an on-premises provider'),
        ("answering", "local", "fake-embedding", '"fake-embedding" of provider "local" is not a registered answering'),
        ("embedding", "local", "local-answering", '"local-answering" of provider "local" is not a registered embedding'),
        ("answering", "reranking", "fake-reranking", '"fake-reranking" of provider "reranking" is not a registered'),
        ("embedding", "nowhere", "fake-embedding", '"fake-embedding" of provider "nowhere" is not a registered'),
    ],
)
async def test_a_default_that_is_not_an_on_premises_model_of_its_purpose_is_refused_and_nothing_changes(
    client, purpose, provider, name, refusal
):
    hub = await hub_with_editor(client)
    before = (await client.get("/admin/providers", headers=hub.admin)).json()

    refused = await name_default(client, hub.admin, purpose, provider, name)

    assert refused.status_code == 422
    assert refusal in refused.json()["detail"]
    assert (await client.get("/admin/providers", headers=hub.admin)).json() == before


async def test_only_a_system_administrator_names_a_default_or_sets_a_limit(client):
    hub = await hub_with_editor(client)
    await add_user(client, "boris@example.com")
    boris = auth_header(await login(client, "boris@example.com"))

    assert (await name_default(client, boris, "answering", "local", "local-answering")).status_code == 403
    assert (await set_limit(client, boris, "relevance", 0.3)).status_code == 403
    assert (await client.put(f"{LIMITS}/checking", json={"limit": 0.3})).status_code == 401
    assert (await security_events(client, type="default_model_set")) == []


# ---------- the default embedding model ----------


async def test_a_new_default_embedding_model_leaves_existing_hubs_searchable_by_their_own_and_a_new_hub_starts_with_it(
    client,
):
    tea = await hub_with_editor(client)
    await tea.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    await client.providers.register_model("local", "local-embedding-2", "embedding", dimensions=16)

    named = await name_default(client, tea.admin, "embedding", "local", "local-embedding-2")
    coffee = await create_hub(client, token_of(tea.admin), "Coffee")

    assert named.status_code == 200, named.text
    assert (await models_of(tea)).json()["embedding_model"] == LOCAL_EMBEDDING
    assert await embedding_model_of(client, coffee, tea.admin) == {"provider": "local", "name": "local-embedding-2"}
    await ask_in_hub(client, tea, "How hot is oolong steeped?")
    [record] = await records(client)
    assert record.end == "answered"
    # The former default stays registered and keeps answering Tea's questions; nothing was rebuilt.
    assert ("local", "fake-embedding", False, None) in models_by_purpose(named.json())["embedding"]


async def test_more_than_one_on_premises_embedding_model_may_be_registered_and_one_is_chosen_at_creation(client):
    hub = await hub_with_editor(client)
    await client.providers.register_model("local", "local-embedding-2", "embedding", dimensions=16)

    coffee = await create_hub(
        client, token_of(hub.admin), "Coffee", embedding_model={"provider": "local", "name": "local-embedding-2"}
    )

    assert await embedding_model_of(client, coffee, hub.admin) == {"provider": "local", "name": "local-embedding-2"}


async def test_naming_a_default_is_a_security_event_with_the_old_and_new_model_and_each_hub_pinned(client, sessions):
    hub = await hub_with_editor(client)
    await create_hub(client, token_of(hub.admin), "Coffee")
    await client.providers.register_model("local", "local-embedding-2", "embedding", dimensions=16)
    # A hub created before hubs kept their embedding model by name follows the default: no request makes one now.
    async with sessions() as session:
        await session.execute(
            update(Hub).where(Hub.id == hub.id).values(embedding_provider=None, embedding_model=None)
        )
        await session.commit()

    await name_default(client, hub.admin, "embedding", "local", "local-embedding-2")

    [event] = await security_events(client, type="default_model_set")
    assert (event["actor"]["email"], event["details"]) == (
        "admin@example.com",
        {
            "purpose": "embedding",
            "model_before": "local/fake-embedding",
            "model_after": "local/local-embedding-2",
            "hubs_pinned": 1,
        },
    )
    # The hub that followed the default is pinned to it by name, recorded as a change of its embedding model.
    [pinned] = await security_events(client, type="hub_model_changed")
    assert (pinned["actor"]["email"], pinned["hub"]["id"], pinned["details"]) == (
        "admin@example.com",
        hub.id,
        {"setting": "embedding_model", "before": "installation_default", "after": "local/fake-embedding"},
    )


# ---------- the relevance and checking limits ----------


@pytest.mark.parametrize("which", ["relevance", "checking"])
@pytest.mark.parametrize("limit", [-0.01, 1.01, None, "0.5", True])
async def test_a_limit_outside_0_to_1_is_refused_naming_the_bounds_and_nothing_changes(client, which, limit):
    hub = await hub_with_editor(client)

    refused = await set_limit(client, hub.admin, which, limit)

    assert refused.status_code == 422
    assert "a number from 0 to 1" in str(refused.json()["detail"])
    listed = models_by_purpose((await client.get("/admin/providers", headers=hub.admin)).json())
    assert (listed["reranking"], listed["verification"]) == (
        [("reranking", "fake-reranking", True, 0.5)],
        [("checking", "fake-checking", True, 0.5)],
    )


async def test_the_limits_are_set_only_as_numbers_and_their_models_name_and_address_are_not_changed(client):
    hub = await hub_with_editor(client)

    relevance = await set_limit(client, hub.admin, "relevance", 0)
    checking = await set_limit(client, hub.admin, "checking", 1)
    renamed = await client.put(
        f"{LIMITS}/relevance", headers=hub.admin, json={"limit": 0.3, "name": "other", "address": "http://x"}
    )

    assert (relevance.status_code, checking.status_code, renamed.status_code) == (200, 200, 422)
    listed = checking.json()
    by_purpose = models_by_purpose(listed)
    assert (by_purpose["reranking"], by_purpose["verification"]) == (
        [("reranking", "fake-reranking", True, 0)],
        [("checking", "fake-checking", True, 1)],
    )
    assert {p["name"]: p["address"] for p in listed}["reranking"] == "http://127.0.0.1:8081"


async def test_a_changed_relevance_limit_ends_the_next_first_question_of_a_session_not_found(client):
    hub = await hub_with_editor(client)
    await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    client.providers.reranking.otherwise = 0.6
    await ask_in_hub(client, hub, "Before?")

    changed = await set_limit(client, hub.admin, "relevance", 0.7)
    await ask_in_hub(client, hub, "After?")

    assert changed.status_code == 200, changed.text
    assert [(r.question, r.end) for r in await records(client)] == [("Before?", "answered"), ("After?", "not_found")]


async def test_setting_a_limit_is_a_security_event_with_the_old_and_new_limit(client):
    hub = await hub_with_editor(client)

    await set_limit(client, hub.admin, "checking", 0.8)
    await set_limit(client, hub.admin, "relevance", 0.25)

    relevance, checking = await security_events(client, type="model_limit_set")
    assert (checking["actor"]["email"], checking["details"]) == (
        "admin@example.com",
        {"limit": "checking", "limit_before": 0.5, "limit_after": 0.8},
    )
    assert relevance["details"] == {"limit": "relevance", "limit_before": 0.5, "limit_after": 0.25}
