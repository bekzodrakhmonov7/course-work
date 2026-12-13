"""A system administrator registers providers and their models on the administration page (FR-17, docs/adr/0027).

A provider is registered with its name, kind, address, location and access key; afterwards only its address and access
key change. A model is added to a provider and removed from it; a provider is removed. Each save keeps the rules the
providers file was imported under. Nothing a hub uses, archived hubs included, is removed. On saving a model the wiki
asks its provider whether it serves it, and warns, saving all the same, when it does not or cannot be asked. Each act
is a security event; the access key is never in one, nor in any answer.

The registry starts as tests/providers.toml registers it: "local" (ollama, on premises), the TEI providers of the
reranking and checking models, and "cloud" (openai). The providers' services are fakes (`client.provider_services`).
"""

from sqlalchemy import delete, update

from course_work.models import Hub, RegisteredProvider
from tests.api import add_system_administrator, add_user, run_the_worker, security_events, signed_in, token_of
from tests.hubs import HubOverHttp, archive, create_hub, hub_with_editor
from tests.models import CLOUD_ANSWERING, CLOUD_EMBEDDING, change_models

SECRET = "sk-the-secret-access-key"


async def _admin(client) -> dict:
    return await signed_in(client, await add_system_administrator(client, "admin@example.com"))


async def _providers(client, headers) -> dict[str, dict]:
    listed = await client.get("/admin/providers", headers=headers)
    assert listed.status_code == 200, listed.text
    return {provider["name"]: provider for provider in listed.json()}


def _new(**changes) -> dict:
    return {
        "name": "gpu",
        "kind": "ollama",
        "address": "http://10.0.0.5:11434",
        "location": "on_premises",
        "access_key": None,
    } | changes


async def test_a_registered_provider_is_listed_with_no_models_and_its_access_key_only_as_set(client):
    admin = await _admin(client)

    registered = await client.post(
        "/admin/providers", headers=admin, json=_new(name="mistral", kind="openai", location="cloud",
                                                     address="https://api.mistral.example/v1", access_key=SECRET)
    )

    assert registered.status_code == 201, registered.text
    assert registered.json() == {
        "name": "mistral",
        "kind": "openai",
        "address": "https://api.mistral.example/v1",
        "location": "cloud",
        "access_key_set": True,
        "models": [],
        "switched_on": True,
        "hubs": {"answering": 0, "embedding": 0},
    }
    assert (await _providers(client, admin))["mistral"] == registered.json()
    assert SECRET not in (await client.get("/admin/providers", headers=admin)).text


async def _register(client, headers, **changes) -> dict:
    registered = await client.post("/admin/providers", headers=headers, json=_new(**changes))
    assert registered.status_code == 201, registered.text
    return registered.json()


async def _add_model(client, headers, provider, **model):
    return await client.post(f"/admin/providers/{provider}/models", headers=headers, json=model)


def _removing_model(client, headers, provider, model, purpose):
    return client.delete(
        f"/admin/providers/{provider}/models", headers=headers, params={"model": model, "purpose": purpose}
    )


async def test_registering_breaks_no_rule_of_the_providers_file_each_refused_with_its_sentence(client):
    admin = await _admin(client)
    await _register(client, admin, name="gpu")

    refusals = [
        await client.post("/admin/providers", headers=admin, json=_new(name="bare", address=None)),
        await client.post("/admin/providers", headers=admin, json=_new(name="gpu")),
        await _add_model(client, admin, "gpu", name="bge-m3", purpose="embedding"),
        await _add_model(client, admin, "gpu", name="huge", purpose="embedding", dimensions=100_000),
        await _add_model(client, admin, "reranking", name="qwen3:8b", purpose="answering"),
    ]

    assert [(refused.status_code, refused.json()["detail"]) for refused in refusals] == [
        (422, 'Provider "bare": an on-premises provider needs its address.'),
        (422, 'Provider "gpu": another provider has its name.'),
        (422, 'Provider "gpu": its embedding model "bge-m3" has no dimensions.'),
        (
            422,
            'Provider "gpu": its embedding model "huge" has 100000 dimensions, more than the 1024 the search index '
            "stores.",
        ),
        (
            422,
            'Provider "reranking": a provider of kind tei serves reranking and verification models only, not its '
            'answering model "qwen3:8b".',
        ),
    ]
    listed = await _providers(client, admin)
    assert "bare" not in listed
    assert listed["gpu"]["models"] == []


async def test_an_empty_registry_is_set_up_on_the_page_though_it_has_no_default_model_yet(client, sessions):
    async with sessions() as session:
        await session.execute(delete(RegisteredProvider))
        await session.commit()
    admin = await _admin(client)

    await _register(client, admin, name="gpu")
    added = await _add_model(client, admin, "gpu", name="qwen3:8b", purpose="answering")
    refused = await _add_model(client, admin, "gpu", name="bge-m3", purpose="embedding")

    assert added.status_code == 201, added.text
    assert (refused.status_code, refused.json()["detail"]) == (
        422,
        'Provider "gpu": its embedding model "bge-m3" has no dimensions.',
    )
    assert [m["name"] for m in (await _providers(client, admin))["gpu"]["models"]] == ["qwen3:8b"]


async def test_a_providers_kind_and_location_never_change_its_address_and_access_key_do(client):
    admin = await _admin(client)
    await _register(client, admin, name="gpu")

    refused = [
        await client.patch("/admin/providers/gpu", headers=admin, json={"location": "cloud"}),
        await client.patch("/admin/providers/gpu", headers=admin, json={"kind": "openai"}),
        await client.patch("/admin/providers/gpu", headers=admin, json={"address": None}),
    ]
    moved = await client.patch(
        "/admin/providers/gpu", headers=admin, json={"address": "http://10.0.0.6:11434", "access_key": SECRET}
    )

    never = "A provider's kind and location never change once it is registered: register another provider."
    assert [(r.status_code, r.json()["detail"]) for r in refused] == [
        (422, never),
        (422, never),
        (422, 'Provider "gpu": an on-premises provider needs its address.'),
    ]
    assert moved.status_code == 200, moved.text
    assert {key: moved.json()[key] for key in ("kind", "location", "address", "access_key_set")} == {
        "kind": "ollama",
        "location": "on_premises",
        "address": "http://10.0.0.6:11434",
        "access_key_set": True,
    }
    assert SECRET not in moved.text
    cleared = await client.patch("/admin/providers/gpu", headers=admin, json={"access_key": None})
    assert cleared.json()["access_key_set"] is False


async def test_the_address_of_the_reranking_and_checking_models_provider_is_the_operators_and_never_changes(client):
    admin = await _admin(client)

    refused = [
        await client.patch(f"/admin/providers/{name}", headers=admin, json={"address": "http://elsewhere:80"})
        for name in ("reranking", "checking")
    ]

    assert [(r.status_code, r.json()["detail"]) for r in refused] == [
        (422, f'Provider "{name}" serves the reranking or checking model: its address is the operator\'s.')
        for name in ("reranking", "checking")
    ]
    providers = await _providers(client, admin)
    assert [providers[name]["address"] for name in ("reranking", "checking")] == [
        "http://127.0.0.1:8081",
        "http://127.0.0.1:8082",
    ]


async def test_an_added_model_is_listed_with_its_marks_and_one_the_provider_serves_saves_without_a_warning(client):
    admin = await _admin(client)
    await _register(client, admin, name="gpu")
    # Ollama lists a model named without its tag with the tag "latest".
    client.provider_services.served = ["qwen3:8b", "llama3:latest"]

    qwen = await _add_model(
        client, admin, "gpu", name="qwen3:8b", purpose="answering", takes_no_temperature=True, no_thinking=True
    )
    llama = await _add_model(client, admin, "gpu", name="llama3", purpose="answering")

    assert (qwen.status_code, qwen.json()["warning"]) == (201, None)
    assert (llama.status_code, llama.json()["warning"]) == (201, None)
    assert llama.json()["provider"]["models"] == [
        {
            "name": "qwen3:8b",
            "purpose": "answering",
            "dimensions": None,
            "default": False,
            "limit": None,
            "takes_no_temperature": True,
            "no_thinking": True,
        },
        {
            "name": "llama3",
            "purpose": "answering",
            "dimensions": None,
            "default": False,
            "limit": None,
            "takes_no_temperature": False,
            "no_thinking": False,
        },
    ]
    assert [str(request.url) for request in client.provider_services.asked] == [
        "http://10.0.0.5:11434/api/tags",
        "http://10.0.0.5:11434/api/tags",
    ]


async def test_a_model_the_provider_does_not_serve_or_that_cannot_be_asked_is_saved_with_a_warning(client):
    admin = await _admin(client)
    await _register(
        client,
        admin,
        name="mistral",
        kind="openai",
        location="cloud",
        address="https://api.mistral.example/v1",
        access_key=SECRET,
    )
    client.provider_services.served = ["mistral-small"]

    missing = await _add_model(client, admin, "mistral", name="mistral-large", purpose="answering")
    client.provider_services.unreachable = True
    unasked = await _add_model(client, admin, "mistral", name="mistral-embed", purpose="embedding", dimensions=1024)

    assert (missing.status_code, missing.json()["warning"]) == (
        201,
        'The provider "mistral" does not serve the model "mistral-large"; the model was saved all the same.',
    )
    assert (unasked.status_code, unasked.json()["warning"]) == (
        201,
        'The provider "mistral" could not be asked whether it serves the model "mistral-embed" (ConnectError); the '
        "model was saved all the same.",
    )
    assert [m["name"] for m in (await _providers(client, admin))["mistral"]["models"]] == [
        "mistral-large",
        "mistral-embed",
    ]
    # The provider was asked with its access key, which is in no answer.
    assert client.provider_services.asked[0].headers["Authorization"] == f"Bearer {SECRET}"
    assert SECRET not in missing.text + unasked.text


async def test_removing_what_no_hub_uses_succeeds_and_what_a_hub_uses_is_refused_naming_the_hubs(client):
    tea = await hub_with_editor(client, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    token = token_of(tea.admin)
    coffee = await create_hub(client, token, "Coffee", policy="any_configured_provider")
    changed = await change_models(
        HubOverHttp(client, coffee["id"], tea.admin, tea.editor, tea.viewer), answering_model=CLOUD_ANSWERING
    )
    assert changed.status_code == 200, changed.text
    assert (await archive(client, token, coffee["id"])).status_code == 200
    admin = tea.admin
    await _register(client, admin, name="gpu")
    assert (await _add_model(client, admin, "gpu", name="qwen3:8b", purpose="answering")).status_code == 201

    refusals = [
        await client.delete("/admin/providers/cloud", headers=admin),
        await _removing_model(client, admin, "cloud", "cloud-answering", "answering"),
        await _removing_model(client, admin, "cloud", "cloud-embedding", "embedding"),
        # The installation's default answering model, which the hubs that name none follow.
        await _removing_model(client, admin, "local", "local-answering", "answering"),
    ]
    removed_model = await _removing_model(client, admin, "gpu", "qwen3:8b", "answering")
    removed = await client.delete("/admin/providers/gpu", headers=admin)

    assert [(r.status_code, r.json()["detail"]) for r in refusals] == [
        (409, 'The provider "cloud" is used by the hubs "Coffee", "Tea".'),
        (409, 'The answering model "cloud-answering" of provider "cloud" is used by the hubs "Coffee".'),
        (409, 'The embedding model "cloud-embedding" of provider "cloud" is used by the hubs "Tea".'),
        (409, 'The answering model "local-answering" of provider "local" is used by the hubs "Starter Hub", "Tea".'),
    ]
    assert (removed_model.status_code, removed.status_code) == (204, 204)
    listed = await _providers(client, admin)
    assert "gpu" not in listed
    assert {"cloud", "local"} <= set(listed)


async def test_a_model_whose_passages_a_hub_keeps_is_not_removed(client, sessions):
    tea = await hub_with_editor(client, policy="any_configured_provider", embedding_model=CLOUD_EMBEDDING)
    await tea.create("Oolong is steeped at 90 degrees")
    await run_the_worker(client)
    # As a hub whose passages another model made than the one it names.
    async with sessions() as session:
        await session.execute(
            update(Hub).where(Hub.name == "Tea").values(embedding_provider="local", embedding_model="fake-embedding")
        )
        await session.commit()

    refused = await _removing_model(client, tea.admin, "cloud", "cloud-embedding", "embedding")

    assert (refused.status_code, refused.json()["detail"]) == (
        409,
        'The embedding model "cloud-embedding" of provider "cloud" is used by the hubs "Tea".',
    )


async def test_each_change_of_the_registry_is_a_security_event_with_no_access_key(client):
    admin = await _admin(client)
    await _register(
        client,
        admin,
        name="mistral",
        kind="openai",
        location="cloud",
        address="https://api.mistral.example/v1",
        access_key=SECRET,
    )
    await client.patch("/admin/providers/mistral", headers=admin, json={"access_key": "sk-another"})
    await client.patch("/admin/providers/mistral", headers=admin, json={"address": "https://eu.mistral.example/v1"})
    await _add_model(client, admin, "mistral", name="mistral-large", purpose="answering")
    await _removing_model(client, admin, "mistral", "mistral-large", "answering")
    await client.delete("/admin/providers/mistral", headers=admin)

    events = await security_events(client)

    added = {"model": "mistral-large", "purpose": "answering"}
    assert [
        (e["type"], e["object_type"], e["object_id"], e["actor"]["email"], e["details"])
        for e in reversed(events)
        if e["type"].startswith(("provider_", "model_"))
    ] == [
        ("provider_registered", "provider", "mistral", "admin@example.com", {}),
        ("provider_changed", "provider", "mistral", "admin@example.com", {"access_key_changed": True}),
        (
            "provider_changed",
            "provider",
            "mistral",
            "admin@example.com",
            {"address_before": "https://api.mistral.example/v1", "address_after": "https://eu.mistral.example/v1"},
        ),
        ("model_added", "provider", "mistral", "admin@example.com", added),
        ("model_removed", "provider", "mistral", "admin@example.com", added),
        ("provider_removed", "provider", "mistral", "admin@example.com", {}),
    ]
    assert SECRET not in str(events)
    assert "sk-another" not in str(events)


async def test_only_a_system_administrator_changes_the_registry(client):
    user = await signed_in(client, await add_user(client, "someone@example.com"))

    refused = [
        await client.post("/admin/providers", headers=user, json=_new()),
        await client.patch("/admin/providers/cloud", headers=user, json={"address": "https://elsewhere.test"}),
        await client.delete("/admin/providers/cloud", headers=user),
        await _add_model(client, user, "cloud", name="x", purpose="answering"),
        await _removing_model(client, user, "cloud", "cloud-answering", "answering"),
    ]

    assert [r.status_code for r in refused] == [403] * 5
