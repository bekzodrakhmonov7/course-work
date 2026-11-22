import { describe, expect, it } from "vitest";
import { createFakeApi, fakeHub, fakeMembership, fakePage, fakeUser } from "./fake";

const DAY_MS = 86_400_000;

/** The hub "Docs" with its hub administrator and the pages "Before" and "After"; "root" is a system administrator. */
function wiki() {
  const root = fakeUser({ email: "root@example.com", role: "admin" });
  const hubAdministrator = fakeUser({ email: "lead@example.com" });
  const hub = fakeHub({ name: "Docs" });
  const before = fakePage({ hub_id: hub.id, title: "Before" });
  const after = fakePage({ hub_id: hub.id, title: "After" });
  const api = createFakeApi({
    users: [root, hubAdministrator],
    hubs: [hub],
    pages: [before, after],
    members: [fakeMembership(hub.id, hubAdministrator.id, "admin")],
  });
  const as = (user: typeof root) => {
    api.state.currentUser = user;
    return api;
  };
  return { api, as, hub, before, after, root, hubAdministrator };
}

const daysRestorable = (entry: { deleted_at: string; restorable_until: string }) =>
  (Date.parse(entry.restorable_until) - Date.parse(entry.deleted_at)) / DAY_MS;

describe("the fake API holds the period of restoring as the server does", () => {
  it("is 30 days until set, and is read and set by a system administrator only", async () => {
    const { as, root, hubAdministrator } = wiki();

    expect(await as(root).periodOfRestoring.get()).toEqual({ restorable_days: 30 });
    await expect(as(hubAdministrator).periodOfRestoring.get()).rejects.toMatchObject({ status: 403 });
    await expect(as(hubAdministrator).periodOfRestoring.set(7)).rejects.toMatchObject({ status: 403 });

    expect(await as(root).periodOfRestoring.set(7)).toEqual({ restorable_days: 7 });
    expect(await as(root).periodOfRestoring.get()).toEqual({ restorable_days: 7 });
  });

  it("accepts 1 and 365 days and refuses 0, 366 and a part of a day", async () => {
    const { as, root } = wiki();

    for (const days of [1, 365]) expect(await as(root).periodOfRestoring.set(days)).toEqual({ restorable_days: days });
    for (const days of [0, 366, 1.5]) {
      await expect(as(root).periodOfRestoring.set(days)).rejects.toMatchObject({ status: 422 });
    }
    expect(await as(root).periodOfRestoring.get()).toEqual({ restorable_days: 365 });
  });

  it("holds for how many days a question record is kept: 365 until set, 1 to 3650, a system administrator's only", async () => {
    const { as, root, hubAdministrator } = wiki();

    expect(await as(root).questionRecordsPeriod.get()).toEqual({ kept_days: 365 });
    await expect(as(hubAdministrator).questionRecordsPeriod.get()).rejects.toMatchObject({ status: 403 });
    await expect(as(hubAdministrator).questionRecordsPeriod.set(7)).rejects.toMatchObject({ status: 403 });
    for (const days of [0, 3651, 1.5]) {
      await expect(as(root).questionRecordsPeriod.set(days)).rejects.toMatchObject({ status: 422 });
    }

    expect(await as(root).questionRecordsPeriod.set(3650)).toEqual({ kept_days: 3650 });
    expect(await as(root).questionRecordsPeriod.get()).toEqual({ kept_days: 3650 });
  });

  it("dates a deletion by the period in force when the page is deleted, and tells every user the period", async () => {
    const { as, hub, before, after, root, hubAdministrator } = wiki();
    await as(hubAdministrator).pages.remove(hub.id, before.id);

    await as(root).periodOfRestoring.set(7);
    await as(hubAdministrator).pages.remove(hub.id, after.id);

    const entries = await as(hubAdministrator).deletedPages.list(hub.id);
    expect(Object.fromEntries(entries.map((e) => [e.title, daysRestorable(e)]))).toEqual({ After: 7, Before: 30 });
    expect((await as(hubAdministrator).auth.me(`fake-token-${hubAdministrator.id}`)).restorable_days).toBe(7);
  });
});
