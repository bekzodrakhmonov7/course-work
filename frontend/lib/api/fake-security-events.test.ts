import { describe, expect, it } from "vitest";
import type { ProviderPublic, SecurityEventPublic } from "./types";
import { createFakeApi, fakeUser } from "./fake";

/** "root" is a system administrator, "ann" is not; the cloud provider "acme" answers for 2 hubs. */
function wiki(securityEvents: SecurityEventPublic[] = []) {
  const root = fakeUser({ email: "root@example.com", full_name: "Root", role: "admin" });
  const ann = fakeUser({ email: "ann@example.com" });
  const acme: ProviderPublic = {
    name: "acme",
    location: "cloud",
    models: [{ name: "acme-large", purpose: "answering" }],
    switched_on: true,
    hubs: { answering: 2, embedding: 0 },
  };
  const api = createFakeApi({ users: [root, ann], providers: [acme], securityEvents });
  const as = (user: typeof root) => {
    api.state.currentUser = user;
    return api;
  };
  return { api, as, root, ann };
}

const event = (overrides: Partial<SecurityEventPublic>): SecurityEventPublic => ({
  occurred_at: "2026-11-20T10:00:00Z",
  type: "provider_switched_on",
  actor: null,
  actor_email: null,
  object_type: "provider",
  object_id: "acme",
  hub: null,
  outcome: "success",
  source_address: "10.0.0.1",
  details: {},
  ...overrides,
});

describe("the fake API keeps the security events as the server does", () => {
  it("records switching a provider off and on, and serves them newest first to a system administrator only", async () => {
    const { as, root, ann } = wiki();

    await as(root).providers.switchOff("acme");
    await as(root).providers.switchOn("acme");
    const read = await as(root).securityEvents.list();

    expect(read.events.map((e) => [e.type, e.actor?.name, e.object_id, e.details])).toEqual([
      ["provider_switched_on", "Root", "acme", {}],
      ["provider_switched_off", "Root", "acme", { hubs_given_the_default: 2 }],
    ]);
    expect([read.page, read.pages, read.total]).toEqual([1, 1, 2]);
    await expect(as(ann).securityEvents.list()).rejects.toMatchObject({ status: 403 });
  });

  it("filters by type, hub, person, outcome and period, 50 a page", async () => {
    const tea = { id: "tea", name: "Tea" };
    const many = Array.from({ length: 51 }, (_, i) =>
      event({ occurred_at: new Date(Date.UTC(2026, 10, 1, 0, i)).toISOString() })
    );
    const { as, root } = wiki([
      ...many,
      event({ occurred_at: "2026-11-21T10:00:00Z", type: "provider_switched_off", hub: tea, outcome: "refused" }),
    ]);
    const api = as(root);

    expect((await api.securityEvents.list({ type: "provider_switched_off" })).total).toBe(1);
    expect((await api.securityEvents.list({ hub_id: "tea" })).events[0].outcome).toBe("refused");
    expect((await api.securityEvents.list({ outcome: "refused" })).total).toBe(1);
    expect((await api.securityEvents.list({ actor_id: root.id })).total).toBe(0);
    expect((await api.securityEvents.list({ from: "2026-11-21T10:00:00Z" })).total).toBe(1);
    expect((await api.securityEvents.list({ to: "2026-11-21T10:00:00Z" })).total).toBe(51);
    const second = await api.securityEvents.list({ page: 2 });
    expect([second.events.length, second.pages, second.total]).toEqual([2, 2, 52]);
    expect(second.events[1].occurred_at).toBe(many[0].occurred_at);
  });
});
