import { describe, expect, it } from "vitest";
import { createFakeApi, fakeHub, fakeMembership, fakePage, fakeUser } from "./fake";

/** The hub "Docs" with a hub administrator, the editors Ann and Bob, a viewer and an outsider; Ann created "Ann's". */
function hubWithTwoEditors() {
  const hubAdministrator = fakeUser({ email: "lead@example.com" });
  const ann = fakeUser({ email: "ann@example.com" });
  const bob = fakeUser({ email: "bob@example.com" });
  const viewer = fakeUser({ email: "viewer@example.com" });
  const outsider = fakeUser({ email: "out@example.com" });
  const hub = fakeHub({ name: "Docs" });
  const anns = fakePage({ hub_id: hub.id, title: "Ann's", created_by_id: ann.id });
  const bobs = fakePage({ hub_id: hub.id, title: "Bob's", created_by_id: bob.id });
  const api = createFakeApi({
    users: [hubAdministrator, ann, bob, viewer, outsider],
    hubs: [hub],
    pages: [anns, bobs],
    members: [
      fakeMembership(hub.id, hubAdministrator.id, "admin"),
      fakeMembership(hub.id, ann.id, "editor"),
      fakeMembership(hub.id, bob.id, "editor"),
      fakeMembership(hub.id, viewer.id, "viewer"),
    ],
  });
  const as = (user: typeof ann) => {
    api.state.currentUser = user;
    return api;
  };
  return { api, as, hub, anns, bobs, hubAdministrator, ann, bob, viewer, outsider };
}

describe("the fake API decides who changes pages as the server does", () => {
  it("refuses a viewer and someone who is not a member who creates, updates or removes a page", async () => {
    const { api, as, hub, anns, viewer, outsider } = hubWithTwoEditors();

    for (const [user, message] of [
      [viewer, "Insufficient hub role"],
      [outsider, "Hub access required"],
    ] as const) {
      as(user);
      await expect(api.pages.create(hub.id, { title: "New" })).rejects.toMatchObject({ status: 403, message });
      await expect(api.pages.update(hub.id, anns.id, { title: "Renamed" })).rejects.toMatchObject({ status: 403, message });
      await expect(api.pages.remove(hub.id, anns.id)).rejects.toMatchObject({ status: 403, message });
    }

    expect(api.state.pages.map((p) => p.title)).toEqual(["Ann's", "Bob's"]);
  });

  it("refuses an editor who moves or removes a page they did not create, and lets them save it", async () => {
    const { api, as, hub, anns, bobs, bob } = hubWithTwoEditors();
    as(bob);

    await expect(api.pages.update(hub.id, anns.id, { parent_id: bobs.id })).rejects.toMatchObject({ status: 403 });
    await expect(api.pages.remove(hub.id, anns.id)).rejects.toMatchObject({ status: 403 });
    expect(anns.parent_id).toBeNull();
    expect(api.state.pages).toContain(anns);

    await api.pages.update(hub.id, anns.id, { title: "Ann's, edited by Bob" });
    expect((await api.pages.get(hub.id, anns.id)).title).toBe("Ann's, edited by Bob");
  });

  it("lets an editor move and remove a page they created, also under another editor's page", async () => {
    const { api, as, hub, anns, bobs, ann } = hubWithTwoEditors();
    as(ann);

    await api.pages.update(hub.id, anns.id, { parent_id: bobs.id });
    expect((await api.pages.get(hub.id, anns.id)).parent_id).toBe(bobs.id);

    await api.pages.remove(hub.id, anns.id);
    await expect(api.pages.get(hub.id, anns.id)).rejects.toMatchObject({ kind: "not_found" });
  });

  it("lets a hub administrator move and remove any page, one with no recorded creator included", async () => {
    const { api, as, hub, anns, bobs, hubAdministrator } = hubWithTwoEditors();
    const nobodys = fakePage({ hub_id: hub.id, title: "Nobody's" });
    api.state.pages.push(nobodys);
    as(hubAdministrator);

    await api.pages.update(hub.id, anns.id, { parent_id: bobs.id });
    expect((await api.pages.get(hub.id, anns.id)).parent_id).toBe(bobs.id);
    await api.pages.remove(hub.id, nobodys.id);
    await api.pages.remove(hub.id, bobs.id);

    // "Ann's" stood under "Bob's", so it went with it.
    expect(await api.pages.list(hub.id)).toEqual([]);
  });
});
