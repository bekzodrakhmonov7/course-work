import { describe, expect, it } from "vitest";
import type { Usage } from "./types";
import { createFakeApi, fakeUser } from "./fake";

describe("the fake API serves the usage as the server does", () => {
  it("serves its numbers to a system administrator only", async () => {
    const root = fakeUser({ email: "root@example.com", role: "admin" });
    const ann = fakeUser({ email: "ann@example.com" });
    const usage: Usage = {
      hubs: [{ hub_id: "tea", name: "Tea", questions: 2, tokens_in: 10, tokens_out: 1 }],
      people: [],
      today: { user_daily_tokens: 200000, hub_daily_tokens: 2000000, resets_at: "2026-11-23T00:00:00Z", hubs: [], people: [] },
    };
    const api = createFakeApi({ users: [root, ann], usage });

    api.state.currentUser = root;
    expect(await api.usage.read({ from: "2026-11-01T00:00:00Z" })).toEqual(usage);
    api.state.currentUser = ann;
    await expect(api.usage.read()).rejects.toMatchObject({ status: 403 });
  });
});
