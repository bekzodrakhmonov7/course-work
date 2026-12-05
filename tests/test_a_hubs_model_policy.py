"""A hub has a model policy, "local only" or "any configured provider", and its answering model, which also makes the
content scan, and its embedding model (FR-18, docs/adr/0014, docs/adr/0017). The system administrator sets the policy
and the embedding model when creating the hub, and nobody changes either afterwards; its hub administrator chooses the
answering model.

A model is permitted in a hub when its provider is on-premises or the hub's policy is "any configured provider". The
module that gives a model reads the hub's row at each call and checks the rule itself. The fake registry of
tests/providers.toml has an on-premises provider "local" and a cloud provider "cloud", whose fakes record every text
they are given.
"""


import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import Hub, ModelPolicy
from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import ModelRefused
from tests.answers import ask_in_hub
from tests.api import add_system_administrator, add_user, auth_header, run_the_worker, security_events, signed_in, time_passes, token_of
from tests.fakes import FakeProviders
from tests.hubs import HubOverHttp, archive_and_bring_back, create_hub, hub_with_editor

# ---------- the module ----------


@pytest.mark.parametrize("use", list(Use))
@pytest.mark.parametrize("location, provider", [("on_premises", "local"), ("cloud", "cloud")])
@pytest.mark.parametrize("policy", list(ModelPolicy))
async def test_the_module_gives_a_hubs_model_only_when_its_policy_permits_the_location_of_its_provider(
    sessions, policy, location, provider, use
):
    providers = FakeProviders(sessions)
    async with sessions() as session:
        hub = Hub(
            name="Tea",
            model_policy=policy,
            answering_provider=provider,
            answering_model=f"{provider}-answering",
            embedding_provider=provider,
            embedding_model="fake-embedding" if provider == "local" else "cloud-embedding",
        )
        session.add(hub)
        await session.commit()

    if location == "on_premises" or policy is ModelPolicy.any_configured_provider:
        given = await providers.model_giver.model(hub.id, use)
        expected = "fake-embedding" if (use, provider) == (Use.embedding, "local") else f"{provider}-{use.value}"
        assert (given.provider, given.name, given.location) == (provider, expected, location)
        assert given.model is getattr(providers, provider).model(use)
    else:
        with pytest.raises(ModelRefused):
            await providers.model_giver.model(hub.id, use)


@pytest.mark.parametrize(
    "stored",
    [
        {"answering_provider": "cloud", "answering_model": "cloud-embedding"},
        {"answering_provider": "local", "answering_model": "no-such-model"},
        {"answering_provider": "elsewhere", "answering_model": "local-answering"},
    ],
)
async def test_a_hub_whose_row_names_a_model_not_registered_for_the_use_is_refused(sessions, stored):
    providers = FakeProviders(sessions)
    async with sessions() as session:
        hub = Hub(name="Tea", model_policy=ModelPolicy.any_configured_provider, **stored)
        session.add(hub)
        await session.commit()

    with pytest.raises(ModelRefused):
        await providers.model_giver.model(hub.id, Use.answering)


# ---------- the hub's settings, over HTTP ----------

LOCAL_ANSWERING = {"provider": "local", "name": "local-answering"}
CLOUD_ANSWERING = {"provider": "cloud", "name": "cloud-answering"}
LOCAL_EMBEDDING = {"provider": "local", "name": "fake-embedding"}
RERANKING = {"provider": "reranking", "name": "fake-reranking"}
CHECKING = {"provider": "checking", "name": "fake-checking"}
# The answering model as the hub's settings read it: the installation's default, or chosen by name.
DEFAULT_LOCAL_ANSWERING = {**LOCAL_ANSWERING, "installation_default": True}
LOCAL_ANSWERING_BY_NAME = {**LOCAL_ANSWERING, "installation_default": False}
CLOUD_ANSWERING_BY_NAME = {**CLOUD_ANSWERING, "installation_default": False}


async def _models(hub: HubOverHttp, headers: dict | None = None):
    return await hub.client.get(f"/hubs/{hub.id}/models", headers=headers or hub.admin)


async def _change(hub: HubOverHttp, headers: dict | None = None, **change):
    return await hub.client.patch(f"/hubs/{hub.id}/models", headers=headers or hub.admin, json=change)


# ---------- creating a hub ----------

CLOUD_EMBEDDING = {"provider": "cloud", "name": "cloud-embedding"}


async def _create(client, token: str, name: str = "Coffee", **models):
    """`token`'s user creates a hub named `name`, its own hub administrator, with `models`; the response."""
    me = await client.get("/auth/me", headers=auth_header(token))
    return await client.post(
        "/hubs",
        headers=auth_header(token),
        json={"name": name, "hub_administrator_id": me.json()["id"], **models},
    )


async def _creations(client) -> list[dict]:
    """The security events of hubs created, oldest first, each as its fields."""
    return [
        {
            "hub_id": event["object_id"],
            "policy": event["details"]["policy"],
            "embedding_model": event["details"]["embedding_model"],
            "by": event["actor"]["email"],
        }
        for event in reversed(await security_events(client, type="hub_created"))
    ]


async def _directory(hub: HubOverHttp) -> dict[str, dict]:
    listed = await hub.client.get("/admin/hubs", headers=hub.admin)
    assert listed.status_code == 200, listed.text
    return {entry["name"]: entry for entry in listed.json()}


async def test_a_hub_created_under_any_configured_provider_with_a_cloud_embedding_model_is_indexed_by_it(client):
    hub = await hub_with_editor(client, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)

    events = await ask_in_hub(client, hub, "How hot is oolong steeped?")

    read = (await _models(hub)).json()
    assert (read["policy"], read["embedding_model"], read["answering_model"]) == (
        "any_configured_provider",
        CLOUD_EMBEDDING,
        DEFAULT_LOCAL_ANSWERING,
    )
    assert [e["type"] for e in events] == ["sentence", "done"]
    assert {"Oolong is steeped at 90 degrees", "How hot is oolong steeped?"} <= set(
        client.providers.cloud.embedding.received
    )
    assert "Oolong is steeped at 90 degrees" not in client.providers.local.embedding.received
    entry = (await _directory(hub))["Tea"]
    assert (entry["policy"], entry["embedding_model"]) == ("any_configured_provider", CLOUD_EMBEDDING)


async def test_a_hub_created_with_no_policy_named_is_local_only_with_the_default_embedding_model_and_sends_nothing_out(
    client,
):
    hub = await hub_with_editor(client)
    page_id = await hub.create("Oolong is steeped at 90 degrees")
    await hub.upload(page_id, "notes.pdf", b"%PDF-1.4\n|darjeeling")
    await run_the_worker(client)
    await hub.save(page_id, "Sencha is steeped at 70 degrees")
    await run_the_worker(client)

    events = await ask_in_hub(client, hub, "How hot is sencha steeped?")

    assert [e["type"] for e in events] == ["sentence", "done"]
    assert "Sencha is steeped at 70 degrees" in client.providers.local.scan.asked
    assert client.providers.cloud.received == []
    entry = (await _directory(hub))["Tea"]
    assert (entry["policy"], entry["embedding_model"]) == ("local_only", LOCAL_EMBEDDING)


@pytest.mark.parametrize("policy", ["local_only", "any_configured_provider"])
async def test_every_member_reads_the_hubs_policy_though_only_its_hub_administrator_reads_its_models(client, policy):
    hub = await hub_with_editor(client, policy=policy)

    for member in (hub.admin, hub.editor, hub.viewer):
        read = await hub.client.get(f"/hubs/{hub.id}", headers=member)
        assert read.status_code == 200, read.text
        assert read.json()["policy"] == policy
    assert (await _models(hub, hub.viewer)).status_code == 403


@pytest.mark.parametrize(
    "models, detail",
    [
        (
            {"embedding_model": CLOUD_EMBEDDING},
            '"cloud-embedding" of provider "cloud" is not permitted by the hub\'s model policy',
        ),
        (
            {"policy": "local_only", "embedding_model": CLOUD_EMBEDDING},
            '"cloud-embedding" of provider "cloud" is not permitted by the hub\'s model policy',
        ),
        (
            {"policy": "any_configured_provider", "embedding_model": CLOUD_ANSWERING},
            '"cloud-answering" of provider "cloud" is not a registered embedding model',
        ),
        (
            {"policy": "any_configured_provider", "embedding_model": {"provider": "nowhere", "name": "x"}},
            '"x" of provider "nowhere" is not a registered embedding model',
        ),
        (
            {"embedding_model": RERANKING},
            '"fake-reranking" of provider "reranking" is not a registered embedding model',
        ),
    ],
)
async def test_an_embedding_model_the_policy_does_not_permit_or_not_registered_for_embedding_is_refused_and_no_hub_is_left(
    client, models, detail
):
    hub = await hub_with_editor(client)
    before = await _creations(client)

    refused = await _create(client, token_of(hub.admin), **models)

    assert (refused.status_code, refused.json()["detail"]) == (400, detail)
    assert set(await _directory(hub)) == {"Starter Hub", "Tea"}
    assert await _creations(client) == before


async def test_only_a_system_administrator_creates_a_hub_and_the_creation_records_its_policy_and_embedding_model(
    client,
):
    hub = await hub_with_editor(client)
    before = len(await _creations(client))
    editor = token_of(hub.editor)
    admin = token_of(hub.admin)

    refused = await _create(client, editor, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    created = await _create(client, admin, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    local = await _create(client, admin, "Cocoa")

    assert refused.status_code == 403, refused.text
    assert (created.status_code, local.status_code) == (201, 201)
    assert (await _creations(client))[before:] == [
        {
            "hub_id": created.json()["id"],
            "policy": "any_configured_provider",
            "embedding_model": "cloud/cloud-embedding",
            "by": "admin@example.com",
        },
        {
            "hub_id": local.json()["id"],
            "policy": "local_only",
            "embedding_model": "local/fake-embedding",
            "by": "admin@example.com",
        },
    ]


@pytest.mark.parametrize(
    "change",
    [
        {"policy": "any_configured_provider"},
        {"policy": "local_only"},
        {"embedding_model": LOCAL_EMBEDDING},
        {"embedding_model": CLOUD_EMBEDDING},
        {"policy": "local_only", "answering_model": "installation_default"},
    ],
)
async def test_nobody_changes_a_hubs_policy_or_embedding_model_afterwards_its_system_administrator_and_hub_administrator_included(
    client, change
):
    # Tea's hub administrator is the first system administrator.
    hub = await hub_with_editor(client, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    before = (await _models(hub)).json()

    refused = await _change(hub, **change)

    assert refused.status_code == 422, refused.text
    assert (await _models(hub)).json() == before
    assert await _records(client) == []


async def test_a_new_hub_is_local_only_with_the_installations_defaults_and_may_choose_among_local_answering_models(
    client,
):
    hub = await hub_with_editor(client)

    read = await _models(hub)

    assert read.status_code == 200, read.text
    assert read.json() == {
        "policy": "local_only",
        "answering_model": DEFAULT_LOCAL_ANSWERING,
        "default_answering_model": LOCAL_ANSWERING,
        "embedding_model": LOCAL_EMBEDDING,
        "models": [{**LOCAL_ANSWERING, "purpose": "answering", "location": "on_premises"}],
    }


async def test_under_any_configured_provider_with_a_cloud_answering_model_the_next_question_reaches_the_cloud(client):
    hub = await hub_with_editor(client, policy="any_configured_provider")
    await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    await ask_in_hub(client, hub, "Before?")

    changed = await _change(hub, answering_model=CLOUD_ANSWERING)
    events = await ask_in_hub(client, hub, "After?")

    assert changed.status_code == 200, changed.text
    assert (changed.json()["policy"], changed.json()["answering_model"]) == (
        "any_configured_provider",
        CLOUD_ANSWERING_BY_NAME,
    )
    assert [e["type"] for e in events] == ["sentence", "done"]
    assert client.providers.local.answering.received[-1] == "Before?"
    assert client.providers.cloud.answering.received[-1] == "After?"
    assert "Before?" not in client.providers.cloud.received


async def test_a_hub_created_under_any_configured_provider_may_choose_among_every_answering_model(client):
    hub = await hub_with_editor(client, policy="any_configured_provider")

    read = (await _models(hub)).json()

    assert (read["policy"], read["answering_model"], read["embedding_model"]) == (
        "any_configured_provider",
        DEFAULT_LOCAL_ANSWERING,
        LOCAL_EMBEDDING,
    )
    assert {(m["provider"], m["name"]) for m in read["models"]} == {
        ("local", "local-answering"),
        ("cloud", "cloud-answering"),
    }


@pytest.mark.parametrize(
    "change, detail",
    [
        (
            {"answering_model": CLOUD_ANSWERING},
            '"cloud-answering" of provider "cloud" is not permitted by the hub\'s model policy',
        ),
        (
            {"answering_model": {"provider": "local", "name": "no-such-model"}},
            '"no-such-model" of provider "local" is not a registered answering model',
        ),
        (
            {"answering_model": {"provider": "nowhere", "name": "local-answering"}},
            '"local-answering" of provider "nowhere" is not a registered answering model',
        ),
        ({"answering_model": LOCAL_EMBEDDING}, '"fake-embedding" of provider "local" is not a registered answering model'),
        # The reranking and checking models are the installation's: no hub chooses them.
        ({"answering_model": RERANKING}, '"fake-reranking" of provider "reranking" is not a registered answering model'),
        ({"answering_model": CHECKING}, '"fake-checking" of provider "checking" is not a registered answering model'),
    ],
)
async def test_a_model_the_policy_does_not_permit_or_not_registered_for_the_use_is_refused_and_nothing_changes(
    client, change, detail
):
    hub = await hub_with_editor(client)
    before = (await _models(hub)).json()

    refused = await _change(hub, **change)

    assert (refused.status_code, refused.json()["detail"]) == (400, detail)
    assert (await _models(hub)).json() == before


async def test_a_hub_following_the_default_answers_by_a_new_default_and_one_that_chose_the_default_by_name_keeps_it(
    client,
):
    following = await hub_with_editor(client, policy="any_configured_provider")
    token = token_of(following.admin)
    # Its hub administrator writes in it and asks.
    coffee = await create_hub(client, token, "Coffee", policy="any_configured_provider")
    by_name = HubOverHttp(client, coffee["id"], *[following.admin] * 3)
    for hub in (following, by_name):
        await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    chosen = await _change(by_name, answering_model=LOCAL_ANSWERING)
    assert (chosen.status_code, chosen.json()["answering_model"]) == (200, LOCAL_ANSWERING_BY_NAME)

    client.providers.make_default_answering_model("cloud", "cloud-answering")
    await ask_in_hub(client, following, "Following?")
    await ask_in_hub(client, by_name, "By name?")

    assert (await _models(following)).json()["answering_model"] == {**CLOUD_ANSWERING, "installation_default": True}
    read = (await _models(by_name)).json()
    assert (read["answering_model"], read["default_answering_model"]) == (LOCAL_ANSWERING_BY_NAME, CLOUD_ANSWERING)
    assert client.providers.cloud.answering.received[-1] == "Following?"
    assert client.providers.local.answering.received[-1] == "By name?"
    assert "By name?" not in client.providers.cloud.received


async def test_choosing_the_installations_default_after_a_model_by_name_returns_the_hub_to_following_the_default(
    client,
):
    hub = await hub_with_editor(client, policy="any_configured_provider")
    await _change(hub, answering_model=CLOUD_ANSWERING)

    returned = await _change(hub, answering_model="installation_default")

    assert (returned.status_code, returned.json()["answering_model"]) == (200, DEFAULT_LOCAL_ANSWERING)
    client.providers.make_default_answering_model("cloud", "cloud-answering")
    assert (await _models(hub)).json()["answering_model"] == {**CLOUD_ANSWERING, "installation_default": True}


async def test_leaving_the_answering_model_out_leaves_it_as_it_is(client):
    hub = await hub_with_editor(client)
    await _change(hub, answering_model=LOCAL_ANSWERING)

    changed = await _change(hub)

    assert (changed.status_code, changed.json()["answering_model"]) == (200, LOCAL_ANSWERING_BY_NAME)


async def _write_past_the_routes(client, hub: HubOverHttp, **row) -> None:
    async with client.sessions() as session:
        await session.execute(update(Hub).where(Hub.id == hub.id).values(**row))
        await session.commit()


async def test_a_local_only_hub_whose_row_names_a_cloud_model_is_refused_by_the_module_and_sends_nothing(client):
    hub = await hub_with_editor(client)
    page_id = await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    await _write_past_the_routes(client, hub, answering_provider="cloud", answering_model="cloud-answering")

    events = await ask_in_hub(client, hub, "Oolong?")

    assert [e["type"] for e in events] == ["error"]

    await hub.save(page_id, "Sencha")
    scanned = await client.worker.step()
    assert (scanned.state.value, scanned.failure) == ("queued", "content scan model failed (ModelRefused)")

    await _write_past_the_routes(
        client,
        hub,
        answering_provider=None,
        answering_model=None,
        embedding_provider="cloud",
        embedding_model="cloud-embedding",
    )
    await time_passes(client, hours=1)  # past the wait before the work is tried again
    embedded = await client.worker.step()
    # The hub is without its embedding model: the version waits, the earlier one staying current.
    assert (embedded.state.value, embedded.failure) == ("queued", "the hub's embedding model is unavailable")
    assert await hub.states(page_id, hub.editor) == [(2, "queued"), (1, "done")]
    assert client.providers.cloud.received == []


# ---------- the scan ----------


async def test_the_scan_is_made_by_the_answering_model_and_reaches_only_its_provider(client):
    hub = await hub_with_editor(client, policy="any_configured_provider")
    page_id = await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    assert "Oolong is steeped at 90 degrees" in client.providers.local.scan.asked
    assert client.providers.cloud.received == []

    await _change(hub, answering_model=CLOUD_ANSWERING)
    await hub.save(page_id, "Sencha is steeped at 70 degrees")
    await run_the_worker(client)

    assert await hub.states(page_id, hub.editor) == [(2, "done"), (1, "done")]
    assert "Sencha is steeped at 70 degrees" in client.providers.cloud.scan.asked
    assert "Sencha is steeped at 70 degrees" not in client.providers.local.scan.asked


async def test_the_settings_offer_no_scans_model_and_refuse_one(client):
    hub = await hub_with_editor(client)

    refused = await _change(hub, scan_model=LOCAL_ANSWERING)

    assert refused.status_code == 422, refused.text
    assert "scan_model" not in (await _models(hub)).json()


async def _a_save_after_the_default_answering_model_is_replaced_becomes_current(client, hub: HubOverHttp) -> None:
    """The configuration's default answering model replaced by another and the wiki restarted: a new version is
    scanned by the new default and becomes current."""
    client.providers.rename_default_answering_model("qwen3")
    await hub.save(hub.page_id, "Assam is steeped at 100 degrees")
    await run_the_worker(client)

    assert (await hub.states(hub.page_id, hub.editor))[0] == (3, "done")
    assert client.providers.local.scan.asked[-1] == "Assam is steeped at 100 degrees"
    answering = {"provider": "local", "name": "qwen3", "installation_default": True}
    assert (await _models(hub)).json()["answering_model"] == answering


async def _a_hub_that_answered_by_the_cloud(client) -> HubOverHttp:
    hub = await hub_with_editor(client, policy="any_configured_provider")
    hub.page_id = await hub.create("Oolong is steeped at 90 degrees")
    await _change(hub, answering_model=CLOUD_ANSWERING)
    await hub.save(hub.page_id, "Sencha is steeped at 70 degrees")
    await run_the_worker(client)
    return hub


async def test_after_a_provider_is_switched_off_the_scan_follows_a_new_default_answering_model(client):
    hub = await _a_hub_that_answered_by_the_cloud(client)

    switched = await client.post("/admin/providers/cloud/switch-off", headers=hub.admin)
    assert switched.status_code == 200, switched.text

    await _a_save_after_the_default_answering_model_is_replaced_becomes_current(client, hub)


# ---------- who may ----------


async def test_the_settings_are_refused_to_editors_and_viewers_non_members_and_a_system_administrator_not_a_member(
    client,
):
    hub = await hub_with_editor(client)
    outsider = await signed_in(client, await add_user(client, "outsider@example.com"))
    system_administrator = await signed_in(client, await add_system_administrator(client, "other-admin@example.com"))

    answers = {}
    for who, headers in [
        ("editor", hub.editor),
        ("viewer", hub.viewer),
        ("non-member", outsider),
        ("system administrator", system_administrator),
    ]:
        for method in ("read", "change"):
            response = await (
                _models(hub, headers)
                if method == "read"
                else _change(hub, headers, answering_model="installation_default")
            )
            answers[who, method] = (response.status_code, response.json()["detail"])

    assert answers == {
        ("editor", "read"): (403, "Insufficient hub role"),
        ("editor", "change"): (403, "Insufficient hub role"),
        ("viewer", "read"): (403, "Insufficient hub role"),
        ("viewer", "change"): (403, "Insufficient hub role"),
        ("non-member", "read"): (403, "Hub access required"),
        ("non-member", "change"): (403, "Hub access required"),
        ("system administrator", "read"): (403, "Hub access required"),
        ("system administrator", "change"): (403, "Hub access required"),
    }


async def test_in_an_archived_hub_the_settings_are_read_and_not_changed(client):
    hub = await hub_with_editor(client)

    async def while_archived() -> None:
        read = await _models(hub)
        refused = await _change(hub, answering_model=LOCAL_ANSWERING)
        default_refused = await _change(hub, answering_model="installation_default")
        editor_refused = await _change(hub, hub.editor, answering_model=LOCAL_ANSWERING)
        assert read.status_code == 200, read.text
        assert (refused.status_code, refused.json()["detail"]) == (403, "Hub is read-only")
        assert (default_refused.status_code, default_refused.json()["detail"]) == (403, "Hub is read-only")
        # The hub role is checked before the archive.
        assert (editor_refused.status_code, editor_refused.json()["detail"]) == (403, "Insufficient hub role")

    await archive_and_bring_back(hub, while_archived)
    assert (await _models(hub)).json()["answering_model"] == DEFAULT_LOCAL_ANSWERING


# ---------- the record ----------


async def _records(client) -> list[dict]:
    """The security events of model changes, oldest first, each as its fields: by the system where no one acted."""
    return [
        {
            "hub_id": event["object_id"],
            **{name: event["details"][name] for name in ("setting", "before", "after")},
            "by": "system" if event["details"].get("by_system") else event["actor"]["email"],
        }
        for event in reversed(await security_events(client, type="hub_model_changed"))
    ]


async def test_a_save_that_changes_nothing_writes_no_record(client):
    hub = await hub_with_editor(client)

    saves = [
        await _change(hub),
        await _change(hub, answering_model="installation_default"),
    ]

    assert [s.status_code for s in saves] == [200] * 2
    assert await _records(client) == []


async def test_a_real_change_of_the_answering_model_writes_one_record_with_before_after_and_who(client):
    hub = await hub_with_editor(client, policy="any_configured_provider")

    await time_passes(client, hours=1)
    await _change(hub, answering_model=CLOUD_ANSWERING)

    await _change(hub, answering_model=CLOUD_ANSWERING)
    await time_passes(client, hours=1)
    await _change(hub, answering_model=LOCAL_ANSWERING)

    await time_passes(client, hours=1)
    await _change(hub, answering_model="installation_default")


    by = {"hub_id": str(hub.id), "setting": "answering_model", "by": "admin@example.com"}
    assert await _records(client) == [
        {**by, "before": "installation_default", "after": "cloud/cloud-answering"},
        # The installation's default, chosen by name, is a change of its own.
        {**by, "before": "cloud/cloud-answering", "after": "local/local-answering"},
        {**by, "before": "local/local-answering", "after": "installation_default"},
    ]


async def test_a_change_refused_by_the_policy_or_the_permission_check_writes_no_record(client):
    hub = await hub_with_editor(client)
    outsider = await signed_in(client, await add_user(client, "outsider@example.com"))

    refused = [
        await _change(hub, answering_model=CLOUD_ANSWERING),
        await _change(hub, answering_model={"provider": "local", "name": "no"}),
        await _change(hub, hub.editor, answering_model=LOCAL_ANSWERING),
        await _change(hub, hub.viewer, answering_model=LOCAL_ANSWERING),
        await _change(hub, outsider, answering_model=LOCAL_ANSWERING),
    ]

    async def while_archived() -> None:
        refused.append(await _change(hub, answering_model=LOCAL_ANSWERING))

    await archive_and_bring_back(hub, while_archived)
    assert [r.status_code for r in refused] == [400, 400, 403, 403, 403, 403]
    assert await _records(client) == []


async def test_a_change_whose_transaction_fails_writes_no_record_and_changes_nothing(client, monkeypatch):
    hub = await hub_with_editor(client)
    before = (await _models(hub)).json()

    async def failing(self) -> None:
        raise ConnectionError("the database went away")

    monkeypatch.setattr(AsyncSession, "commit", failing)
    with pytest.raises(ConnectionError):
        await _change(hub, answering_model=LOCAL_ANSWERING)
    monkeypatch.undo()

    assert await _records(client) == []
    assert (await _models(hub)).json() == before
