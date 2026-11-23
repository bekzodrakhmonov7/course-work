"""A refusal by a limit says which limit it was and when to try again (SR-12, spec "Limits that say why and until when").

Every such refusal is 429 with a sentence, a code, `retry_at` (UTC) and a `Retry-After` header, and is one
`limit_refused` security event naming the limit. The first limit is the general one per network address, 100 requests
a minute.
"""

from datetime import UTC, datetime, timedelta

from tests.api import add_first_system_administrator, from_elsewhere, signed_in

ADDRESS_LIMIT = 100


async def _past_the_address_limit(someone):
    """Ask the wiki one request more than one address may ask in a minute; the last answer."""
    for _ in range(ADDRESS_LIMIT):
        assert (await someone.get("/health")).status_code == 200
    return await someone.get("/health")


async def test_past_the_per_address_limit_the_refusal_says_why_and_until_when(client):
    async with from_elsewhere(client) as someone:
        before = datetime.now(UTC)
        refused = await _past_the_address_limit(someone)

    assert refused.status_code == 429
    body = refused.json()
    assert body["code"] == "address_rate"
    retry_at = datetime.fromisoformat(body["retry_at"])
    assert retry_at.utcoffset() == timedelta(0)
    assert before < retry_at <= before + timedelta(seconds=61)
    assert body["detail"] == f"Too many requests from your network. Try again at {retry_at:%H:%M} UTC."
    assert 1 <= int(refused.headers["Retry-After"]) <= 61


async def test_a_route_with_a_tighter_limit_per_address_refuses_in_the_same_shape(client):
    async with from_elsewhere(client) as someone:
        for _ in range(5):
            await someone.post("/auth/token", data={"username": "nina@example.com", "password": "wrong-password-x"})
        refused = await someone.post("/auth/token", data={"username": "nina@example.com", "password": "x"})

    assert refused.status_code == 429
    assert refused.json()["code"] == "address_rate"
    assert refused.json()["detail"].startswith("Too many requests from your network. Try again at ")
    assert datetime.fromisoformat(refused.json()["retry_at"]) > datetime.now(UTC)
    assert int(refused.headers["Retry-After"]) >= 1


async def test_each_refusal_by_the_per_address_limit_is_one_limit_refused_event_with_the_code_and_the_address(client):
    admin = await add_first_system_administrator(client, "admin@example.com")
    async with from_elsewhere(client) as someone:
        await _past_the_address_limit(someone)
        assert (await someone.get("/health")).status_code == 429
        address = someone._transport.client[0]

    # Read from an address of its own, which the limit has not reached.
    async with from_elsewhere(client) as reader:
        read = await reader.get("/admin/security-events", params={"type": "limit_refused"}, headers=await signed_in(client, admin))
    assert read.status_code == 200, read.text
    events = read.json()["events"]
    assert [(e["type"], e["outcome"], e["source_address"], e["details"], e["actor"]) for e in events] == [
        ("limit_refused", "refused", address, {"limit": "address_rate"}, None),
        ("limit_refused", "refused", address, {"limit": "address_rate"}, None),
    ]


async def test_a_refusal_by_the_per_address_limit_of_someone_signed_in_names_them(client):
    admin = await add_first_system_administrator(client, "admin@example.com")
    async with from_elsewhere(client) as someone:
        someone.headers.update(await signed_in(client, admin))
        assert (await _past_the_address_limit(someone)).status_code == 429

    async with from_elsewhere(client) as reader:
        read = await reader.get("/admin/security-events", params={"type": "limit_refused"}, headers=await signed_in(client, admin))
    [event] = read.json()["events"]
    assert (event["actor"]["email"], event["details"]) == ("admin@example.com", {"limit": "address_rate"})
