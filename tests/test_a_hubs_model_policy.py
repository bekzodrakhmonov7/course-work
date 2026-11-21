"""A hub has a model policy, "local only" or "any configured provider", and its answering model, which also makes the
content scan, and its embedding model; its hub administrator sets them (FR-18, docs/adr/0014, docs/adr/0017).

A model is permitted in a hub when its provider is on-premises or the hub's policy is "any configured provider". The
module that gives a model reads the hub's row at each call and checks the rule itself. The fake registry of
tests/providers.toml has an on-premises provider "local" and a cloud provider "cloud", whose fakes record every text
they are given.
"""

import logging

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from course_work.models import Hub, ModelPolicy
from course_work.services.ai.factory import Use
from course_work.services.ai.model_giver import ModelRefused
from tests.api import add_system_administrator, add_user, run_the_worker, signed_in
from tests.fakes import FakeProviders
from tests.hubs import create_hub
from tests.test_every_model_is_asked_of_one_module import ask
from tests.test_index_status import Hub as HubOverHttp, _archive_and_bring_back, _hub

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
# The answering model as the hub's settings read it: the installation's default, or chosen by name.
DEFAULT_LOCAL_ANSWERING = {**LOCAL_ANSWERING, "installation_default": True}
LOCAL_ANSWERING_BY_NAME = {**LOCAL_ANSWERING, "installation_default": False}
CLOUD_ANSWERING_BY_NAME = {**CLOUD_ANSWERING, "installation_default": False}


async def _models(hub: HubOverHttp, headers: dict | None = None):
    return await hub.client.get(f"/hubs/{hub.id}/models", headers=headers or hub.admin)


async def _change(hub: HubOverHttp, headers: dict | None = None, **change):
    return await hub.client.patch(f"/hubs/{hub.id}/models", headers=headers or hub.admin, json=change)


async def test_a_new_hub_is_local_only_with_the_installations_defaults_and_may_choose_among_local_models(client):
    hub = await _hub(client)

    read = await _models(hub)

    assert read.status_code == 200, read.text
    assert read.json() == {
        "policy": "local_only",
        "answering_model": DEFAULT_LOCAL_ANSWERING,
        "default_answering_model": LOCAL_ANSWERING,
        "embedding_model": LOCAL_EMBEDDING,
        "models": [
            {**LOCAL_ANSWERING, "purpose": "answering", "location": "on_premises"},
            {**LOCAL_EMBEDDING, "purpose": "embedding", "location": "on_premises"},
        ],
        "maintenance": None,
    }


async def test_under_any_configured_provider_with_a_cloud_answering_model_the_next_question_reaches_the_cloud(client):
    hub = await _hub(client)
    await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    await ask(client, hub, "Before?")

    changed = await _change(hub, policy="any_configured_provider", answering_model=CLOUD_ANSWERING)
    events = await ask(client, hub, "After?")

    assert changed.status_code == 200, changed.text
    assert (changed.json()["policy"], changed.json()["answering_model"]) == (
        "any_configured_provider",
        CLOUD_ANSWERING_BY_NAME,
    )
    assert [e["type"] for e in events] == ["token", "sources", "done"]
    assert client.providers.local.answering.received[-1] == "Before?"
    assert client.providers.cloud.answering.received[-1] == "After?"
    assert "Before?" not in client.providers.cloud.received


async def test_returning_to_local_only_sets_the_answering_model_to_the_default_and_nothing_more_reaches_the_cloud(
    client,
):
    hub = await _hub(client)
    page_id = await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    went_to_the_cloud = await _change(hub, policy="any_configured_provider", answering_model=CLOUD_ANSWERING)
    assert went_to_the_cloud.status_code == 200, went_to_the_cloud.text
    await ask(client, hub, "Oolong?")
    await hub.save(page_id, "Sencha is steeped at 70 degrees")
    await run_the_worker(client)
    sent = list(client.providers.cloud.received)
    assert "Oolong?" in sent and "Sencha is steeped at 70 degrees" in sent

    returned = await _change(hub, policy="local_only")
    await hub.save(page_id, "Assam is steeped at 100 degrees")
    await run_the_worker(client)
    events = await ask(client, hub, "Assam?")

    assert returned.status_code == 200, returned.text
    assert {k: returned.json()[k] for k in ("policy", "answering_model")} == {
        "policy": "local_only",
        "answering_model": DEFAULT_LOCAL_ANSWERING,
    }
    assert (await _models(hub)).json() == returned.json()
    assert [e["type"] for e in events] == ["token", "sources", "done"]
    assert client.providers.local.answering.received[-1] == "Assam?"
    assert "Assam is steeped at 100 degrees" in client.providers.local.scan.asked
    assert client.providers.cloud.received == sent


async def test_setting_the_policy_to_any_configured_provider_changes_no_model(client):
    hub = await _hub(client)
    before = (await _models(hub)).json()

    changed = await _change(hub, policy="any_configured_provider")

    assert changed.status_code == 200, changed.text
    assert {**changed.json(), "policy": "local_only", "models": before["models"]} == before
    assert {(m["provider"], m["name"]) for m in changed.json()["models"]} == {
        ("local", "local-answering"),
        ("local", "fake-embedding"),
        ("cloud", "cloud-answering"),
        ("cloud", "cloud-embedding"),
    }


@pytest.mark.parametrize(
    "change, detail",
    [
        (
            {"answering_model": CLOUD_ANSWERING},
            '"cloud-answering" of provider "cloud" is not permitted by the hub\'s model policy',
        ),
        (
            {"policy": "local_only", "answering_model": CLOUD_ANSWERING},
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
        (
            {"embedding_model": {"provider": "cloud", "name": "cloud-embedding"}},
            '"cloud-embedding" of provider "cloud" is not permitted by the hub\'s model policy',
        ),
        (
            {"embedding_model": LOCAL_ANSWERING},
            '"local-answering" of provider "local" is not a registered embedding model',
        ),
    ],
)
async def test_a_model_the_policy_does_not_permit_or_not_registered_for_the_use_is_refused_and_nothing_changes(
    client, change, detail
):
    hub = await _hub(client)
    before = (await _models(hub)).json()

    refused = await _change(hub, **change)

    assert (refused.status_code, refused.json()["detail"]) == (400, detail)
    assert (await _models(hub)).json() == before


async def test_a_refused_choice_leaves_the_policy_set_in_the_same_request_unchanged(client):
    hub = await _hub(client)
    await _change(hub, policy="any_configured_provider", answering_model=CLOUD_ANSWERING)

    refused = await _change(hub, policy="local_only", answering_model=CLOUD_ANSWERING)

    assert refused.status_code == 400, refused.text
    read = (await _models(hub)).json()
    assert (read["policy"], read["answering_model"]) == ("any_configured_provider", CLOUD_ANSWERING_BY_NAME)


async def test_a_hub_following_the_default_answers_by_a_new_default_and_one_that_chose_the_default_by_name_keeps_it(
    client,
):
    following = await _hub(client)
    token = following.admin["Authorization"].removeprefix("Bearer ")
    # Its hub administrator writes in it and asks.
    by_name = HubOverHttp(client, (await create_hub(client, token, "Coffee"))["id"], *[following.admin] * 3)
    for hub in (following, by_name):
        await hub.create("Oolong is steeped at 90 degrees")
        await _change(hub, policy="any_configured_provider")
    await run_the_worker(client)
    chosen = await _change(by_name, answering_model=LOCAL_ANSWERING)
    assert (chosen.status_code, chosen.json()["answering_model"]) == (200, LOCAL_ANSWERING_BY_NAME)

    client.providers.make_default_answering_model("cloud", "cloud-answering")
    await ask(client, following, "Following?")
    await ask(client, by_name, "By name?")

    assert (await _models(following)).json()["answering_model"] == {**CLOUD_ANSWERING, "installation_default": True}
    read = (await _models(by_name)).json()
    assert (read["answering_model"], read["default_answering_model"]) == (LOCAL_ANSWERING_BY_NAME, CLOUD_ANSWERING)
    assert client.providers.cloud.answering.received[-1] == "Following?"
    assert client.providers.local.answering.received[-1] == "By name?"
    assert "By name?" not in client.providers.cloud.received


async def test_choosing_the_installations_default_after_a_model_by_name_returns_the_hub_to_following_the_default(
    client,
):
    hub = await _hub(client)
    await _change(hub, policy="any_configured_provider", answering_model=CLOUD_ANSWERING)

    returned = await _change(hub, answering_model="installation_default")

    assert (returned.status_code, returned.json()["answering_model"]) == (200, DEFAULT_LOCAL_ANSWERING)
    client.providers.make_default_answering_model("cloud", "cloud-answering")
    assert (await _models(hub)).json()["answering_model"] == {**CLOUD_ANSWERING, "installation_default": True}


async def test_leaving_the_answering_model_out_leaves_it_as_it_is(client):
    hub = await _hub(client)
    await _change(hub, answering_model=LOCAL_ANSWERING)

    changed = await _change(hub, policy="local_only")

    assert (changed.status_code, changed.json()["answering_model"]) == (200, LOCAL_ANSWERING_BY_NAME)


async def _write_past_the_routes(client, hub: HubOverHttp, **row) -> None:
    async with client.sessions() as session:
        await session.execute(update(Hub).where(Hub.id == hub.id).values(**row))
        await session.commit()


async def test_a_local_only_hub_whose_row_names_a_cloud_model_is_refused_by_the_module_and_sends_nothing(client):
    hub = await _hub(client)
    page_id = await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    await _write_past_the_routes(client, hub, answering_provider="cloud", answering_model="cloud-answering")

    events = await ask(client, hub, "Oolong?")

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
    client.clock.pass_(hours=1)  # past the wait before the work is tried again
    embedded = await client.worker.step()
    assert (embedded.state.value, embedded.failure) == ("queued", "embedding provider failed (ModelRefused)")
    assert await hub.states(page_id, hub.editor) == [(2, "queued"), (1, "done")]
    assert client.providers.cloud.received == []


# ---------- the scan ----------


async def test_the_scan_is_made_by_the_answering_model_and_reaches_only_its_provider(client):
    hub = await _hub(client)
    page_id = await hub.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    assert "Oolong is steeped at 90 degrees" in client.providers.local.scan.asked
    assert client.providers.cloud.received == []

    await _change(hub, policy="any_configured_provider", answering_model=CLOUD_ANSWERING)
    await hub.save(page_id, "Sencha is steeped at 70 degrees")
    await run_the_worker(client)

    assert await hub.states(page_id, hub.editor) == [(2, "done"), (1, "done")]
    assert "Sencha is steeped at 70 degrees" in client.providers.cloud.scan.asked
    assert "Sencha is steeped at 70 degrees" not in client.providers.local.scan.asked


async def test_the_settings_offer_no_scans_model_and_refuse_one(client):
    hub = await _hub(client)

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
    hub = await _hub(client)
    hub.page_id = await hub.create("Oolong is steeped at 90 degrees")
    await _change(hub, policy="any_configured_provider", answering_model=CLOUD_ANSWERING)
    await hub.save(hub.page_id, "Sencha is steeped at 70 degrees")
    await run_the_worker(client)
    return hub


async def test_after_a_return_to_local_only_the_scan_follows_a_new_default_answering_model(client):
    hub = await _a_hub_that_answered_by_the_cloud(client)

    await _change(hub, policy="local_only")

    await _a_save_after_the_default_answering_model_is_replaced_becomes_current(client, hub)


async def test_after_a_provider_is_switched_off_the_scan_follows_a_new_default_answering_model(client):
    hub = await _a_hub_that_answered_by_the_cloud(client)

    switched = await client.post("/admin/providers/cloud/switch-off", headers=hub.admin)
    assert switched.status_code == 200, switched.text

    await _a_save_after_the_default_answering_model_is_replaced_becomes_current(client, hub)


# ---------- who may ----------


async def test_the_settings_are_refused_to_editors_and_viewers_non_members_and_a_system_administrator_not_a_member(
    client,
):
    hub = await _hub(client)
    outsider = signed_in(await add_user(client, "outsider@example.com"))
    system_administrator = signed_in(await add_system_administrator(client, "other-admin@example.com"))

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
    hub = await _hub(client)

    async def while_archived() -> None:
        read = await _models(hub)
        refused = await _change(hub, policy="any_configured_provider")
        default_refused = await _change(hub, answering_model="installation_default")
        editor_refused = await _change(hub, hub.editor, policy="any_configured_provider")
        assert read.status_code == 200, read.text
        assert (refused.status_code, refused.json()["detail"]) == (403, "Hub is read-only")
        assert (default_refused.status_code, default_refused.json()["detail"]) == (403, "Hub is read-only")
        # The hub role is checked before the archive.
        assert (editor_refused.status_code, editor_refused.json()["detail"]) == (403, "Insufficient hub role")

    await _archive_and_bring_back(hub, while_archived)
    assert (await _models(hub)).json()["policy"] == "local_only"


# ---------- the record ----------


def _records(caplog) -> list[dict]:
    """The records of model changes written, each as its fields."""
    return [r.model_change for r in caplog.records if hasattr(r, "model_change")]


async def test_a_save_that_changes_nothing_writes_no_record(client, caplog):
    hub = await _hub(client)
    caplog.set_level(logging.WARNING)

    saves = [
        await _change(hub),
        await _change(hub, answering_model="installation_default"),
        await _change(hub, policy="local_only", answering_model="installation_default"),
    ]

    assert [s.status_code for s in saves] == [200] * 3
    assert _records(caplog) == []


async def test_a_real_change_of_the_answering_model_writes_one_record_with_before_after_who_and_when(client, caplog):
    hub = await _hub(client)
    await _change(hub, policy="any_configured_provider")
    caplog.clear()
    caplog.set_level(logging.WARNING)

    client.clock.pass_(hours=1)
    await _change(hub, answering_model=CLOUD_ANSWERING)
    first_at = client.clock.now.isoformat()
    await _change(hub, answering_model=CLOUD_ANSWERING)
    client.clock.pass_(hours=1)
    await _change(hub, policy="any_configured_provider", answering_model=LOCAL_ANSWERING)
    second_at = client.clock.now.isoformat()
    client.clock.pass_(hours=1)
    await _change(hub, answering_model="installation_default")
    third_at = client.clock.now.isoformat()

    by = {"hub_id": str(hub.id), "setting": "answering_model", "by": "admin@example.com"}
    assert _records(caplog) == [
        {**by, "before": "installation_default", "after": "cloud/cloud-answering", "at": first_at},
        # The installation's default, chosen by name, is a change of its own.
        {**by, "before": "cloud/cloud-answering", "after": "local/local-answering", "at": second_at},
        {**by, "before": "local/local-answering", "after": "installation_default", "at": third_at},
    ]


async def test_a_change_of_the_policy_writes_a_record_of_it_and_of_each_model_it_changed(client, caplog):
    hub = await _hub(client)
    await _change(hub, policy="any_configured_provider", answering_model=CLOUD_ANSWERING)
    caplog.clear()
    caplog.set_level(logging.WARNING)

    await _change(hub, policy="local_only")

    at = client.clock.now.isoformat()
    by = {"hub_id": str(hub.id), "by": "admin@example.com", "at": at}
    assert _records(caplog) == [
        {**by, "setting": "policy", "before": "any_configured_provider", "after": "local_only"},
        {**by, "setting": "answering_model", "before": "cloud/cloud-answering", "after": "installation_default"},
    ]


async def test_a_change_refused_by_the_policy_or_the_permission_check_writes_no_record(client, caplog):
    hub = await _hub(client)
    outsider = signed_in(await add_user(client, "outsider@example.com"))
    caplog.set_level(logging.WARNING)

    refused = [
        await _change(hub, answering_model=CLOUD_ANSWERING),
        await _change(hub, policy="any_configured_provider", answering_model={"provider": "local", "name": "no"}),
        await _change(hub, hub.editor, answering_model=LOCAL_ANSWERING),
        await _change(hub, hub.viewer, answering_model=LOCAL_ANSWERING),
        await _change(hub, outsider, answering_model=LOCAL_ANSWERING),
    ]

    async def while_archived() -> None:
        refused.append(await _change(hub, answering_model=LOCAL_ANSWERING))

    await _archive_and_bring_back(hub, while_archived)
    assert [r.status_code for r in refused] == [400, 400, 403, 403, 403, 403]
    assert _records(caplog) == []


async def test_a_change_whose_transaction_fails_writes_no_record_and_changes_nothing(client, caplog, monkeypatch):
    hub = await _hub(client)
    before = (await _models(hub)).json()
    caplog.set_level(logging.WARNING)

    async def failing(self) -> None:
        raise ConnectionError("the database went away")

    monkeypatch.setattr(AsyncSession, "commit", failing)
    with pytest.raises(ConnectionError):
        await _change(hub, policy="any_configured_provider", answering_model=CLOUD_ANSWERING)
    monkeypatch.undo()

    assert _records(caplog) == []
    assert (await _models(hub)).json() == before
