import { describe, expect, it } from "vitest";
import { createFakeApi, fakeHub, fakeMembership, fakePage, fakeUser } from "./fake";

/** The hub "Docs" with the current page "Sencha", its editor Ann and its viewer Vic; Ann is signed in. */
function hubWithAViewer() {
  const ann = fakeUser({ email: "ann@example.com" });
  const vic = fakeUser({ email: "vic@example.com" });
  const hub = fakeHub({ name: "Docs" });
  const api = createFakeApi({
    users: [ann, vic],
    hubs: [hub],
    pages: [fakePage({ id: "sencha", hub_id: hub.id, title: "Sencha", created_by_id: ann.id })],
    members: [fakeMembership(hub.id, ann.id, "editor"), fakeMembership(hub.id, vic.id, "viewer")],
    currentUser: ann,
  });
  /** The hub's pages as `who` is served them: title and parent's title. */
  async function tree(who: typeof ann) {
    api.state.currentUser = who;
    const pages = await api.pages.list(hub.id);
    api.state.currentUser = ann;
    const title = (id: string | null) => pages.find((p) => p.id === id)?.title ?? null;
    return Object.fromEntries(pages.map((p) => [p.title, title(p.parent_id)]));
  }
  return { api, hub, ann, vic, tree };
}

describe("the fake API serves a viewer the current version of a page, as the server does", () => {
  it("leaves a page with no current version out of a viewer's pages, a current child page standing at the top of the hub", async () => {
    const { api, hub, ann, vic, tree } = hubWithAViewer();
    const parent = await api.pages.create(hub.id, { title: "Green teas" });
    await api.pages.update(hub.id, "sencha", { parent_id: parent.id });

    expect(await tree(vic)).toEqual({ Sencha: null });
    expect(await tree(ann)).toEqual({ Sencha: "Green teas", "Green teas": null });
    api.makeCurrent();
    expect(await tree(vic)).toEqual({ Sencha: "Green teas", "Green teas": null });
  });
});
