import { describe, expect, it } from "vitest";
import { createFakeApi, fakeHub, fakeMembership, fakePage, fakeUser } from "./fake";

/** The hub "Docs" with a hub administrator, the editor Ann, a viewer and an outsider; "Top" over "Child", "Kept" beside. */
function hubWithPages() {
  const hubAdministrator = fakeUser({ email: "lead@example.com", full_name: "Lead" });
  const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
  const viewer = fakeUser({ email: "viewer@example.com" });
  const outsider = fakeUser({ email: "out@example.com" });
  const hub = fakeHub({ name: "Docs" });
  const top = fakePage({ hub_id: hub.id, title: "Top", created_by_id: ann.id });
  const child = fakePage({ hub_id: hub.id, title: "Child", parent_id: top.id, created_by_id: ann.id });
  const kept = fakePage({ hub_id: hub.id, title: "Kept", created_by_id: ann.id });
  const api = createFakeApi({
    users: [hubAdministrator, ann, viewer, outsider],
    hubs: [hub],
    pages: [top, child, kept],
    members: [
      fakeMembership(hub.id, hubAdministrator.id, "admin"),
      fakeMembership(hub.id, ann.id, "editor"),
      fakeMembership(hub.id, viewer.id, "viewer"),
    ],
  });
  const as = (user: typeof ann) => {
    api.state.currentUser = user;
    return api;
  };
  return { api, as, hub, top, child, hubAdministrator, ann, viewer, outsider };
}

const titles = async (api: ReturnType<typeof createFakeApi>, hubId: string) =>
  (await api.pages.list(hubId)).map((p) => p.title).sort();

describe("the fake API keeps deleted pages and restores them as the server does", () => {
  it("takes a deleted page and the pages under it out of view", async () => {
    const { api, as, hub, top, child, ann } = hubWithPages();

    await as(ann).pages.remove(hub.id, top.id);

    expect(await titles(api, hub.id)).toEqual(["Kept"]);
    for (const gone of [top, child]) {
      await expect(api.pages.get(hub.id, gone.id)).rejects.toMatchObject({ status: 404, message: "Page not found" });
      await expect(api.pages.update(hub.id, gone.id, { content: "lost" })).rejects.toMatchObject({ status: 404 });
    }
    await expect(api.pages.create(hub.id, { title: "Orphan", parent_id: top.id })).rejects.toMatchObject({
      status: 404,
      message: "Parent page not found in this hub",
    });
  });

  it("lists the deletion to a hub administrator with its facts, and refuses everyone else", async () => {
    const { api, as, hub, top, ann, viewer, outsider, hubAdministrator } = hubWithPages();
    const before = Date.now();
    await as(ann).pages.remove(hub.id, top.id);

    const [entry, ...others] = await as(hubAdministrator).deletedPages.list(hub.id);

    expect(others).toEqual([]);
    expect(entry).toMatchObject({ id: top.id, title: "Top", pages_under: 1, parent_is_deleted: false });
    expect(entry.deleted_by?.full_name).toBe("Ann");
    const days = (Date.parse(entry.restorable_until) - Date.parse(entry.deleted_at)) / 86_400_000;
    expect(days).toBe(30);
    expect(Date.parse(entry.deleted_at)).toBeGreaterThanOrEqual(before);
    for (const [user, message] of [
      [ann, "Insufficient hub role"],
      [viewer, "Insufficient hub role"],
      [outsider, "Hub access required"],
    ] as const) {
      await expect(as(user).deletedPages.list(hub.id)).rejects.toMatchObject({ status: 403, message });
    }
  });

  it("restores the page with the pages under it, and a page whose parent is still deleted at the top of the hub", async () => {
    const { api, as, hub, top, child, ann, hubAdministrator } = hubWithPages();
    as(ann);
    await api.pages.remove(hub.id, child.id);
    await api.pages.remove(hub.id, top.id);
    as(hubAdministrator);
    expect((await api.deletedPages.list(hub.id)).map((e) => [e.title, e.parent_is_deleted])).toEqual([
      ["Top", false],
      ["Child", true],
    ]);

    const restored = await api.deletedPages.restore(hub.id, child.id);

    expect(restored.parent_id).toBeNull();
    expect(await titles(api, hub.id)).toEqual(["Child", "Kept"]);
    await api.deletedPages.restore(hub.id, top.id);
    expect(await titles(api, hub.id)).toEqual(["Child", "Kept", "Top"]);
    expect(await api.deletedPages.list(hub.id)).toEqual([]);
  });

  it("refuses an editor who restores, and a hub administrator in an archived hub", async () => {
    const { api, as, hub, top, ann, hubAdministrator } = hubWithPages();
    await as(ann).pages.remove(hub.id, top.id);

    await expect(api.deletedPages.restore(hub.id, top.id)).rejects.toMatchObject({ status: 404 });
    hub.archived_at = new Date().toISOString();
    await expect(as(hubAdministrator).deletedPages.restore(hub.id, top.id)).rejects.toMatchObject({
      status: 403,
      message: "Hub is read-only",
    });
    expect(await api.deletedPages.list(hub.id)).toHaveLength(1);
  });
});
