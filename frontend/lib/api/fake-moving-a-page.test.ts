import { describe, expect, it } from "vitest";
import { createFakeApi, fakeHub, fakeMembership, fakePage, fakeUser } from "./fake";

/**
 * The hub "Docs" with Guides > Backend > Migrations and Roadmap, all created by the editor Ann, and the hub "Other"
 * with one page; Ann is signed in.
 */
function hubWithATree() {
  const ann = fakeUser({ email: "ann@example.com" });
  const hub = fakeHub({ name: "Docs" });
  const other = fakeHub({ name: "Other" });
  const page = (id: string, parent_id: string | null = null, hub_id = hub.id) =>
    fakePage({ id, hub_id, title: id, parent_id, created_by_id: ann.id });
  const api = createFakeApi({
    users: [ann],
    hubs: [hub, other],
    pages: [page("guides"), page("backend", "guides"), page("migrations", "backend"), page("roadmap"), page("elsewhere", null, other.id)],
    members: [fakeMembership(hub.id, ann.id, "editor"), fakeMembership(other.id, ann.id, "editor")],
    currentUser: ann,
  });
  const parentOf = (id: string) => api.state.pages.find((p) => p.id === id)!.parent_id;
  return { api, hub, parentOf };
}

describe("the fake API moves a page as the server does", () => {
  it("puts the page under another page, the pages under it going along, and at the top of the hub for an empty parent", async () => {
    const { api, hub, parentOf } = hubWithATree();

    await api.pages.update(hub.id, "backend", { parent_id: "roadmap" });
    expect([parentOf("backend"), parentOf("migrations")]).toEqual(["roadmap", "backend"]);

    await api.pages.update(hub.id, "backend", { parent_id: null });
    expect(parentOf("backend")).toBeNull();
  });

  it("refuses to put a page under itself, under a page under it, or under a page of another hub, and moves nothing", async () => {
    const { api, hub, parentOf } = hubWithATree();

    await expect(api.pages.update(hub.id, "guides", { parent_id: "guides" })).rejects.toMatchObject({
      status: 400,
      message: "A page cannot be its own parent",
    });
    for (const under of ["backend", "migrations"]) {
      await expect(api.pages.update(hub.id, "guides", { parent_id: under })).rejects.toMatchObject({
        status: 400,
        message: "Cannot set a descendant page as parent",
      });
    }
    for (const missing of ["elsewhere", "no-such-page"]) {
      await expect(api.pages.update(hub.id, "guides", { parent_id: missing })).rejects.toMatchObject({
        status: 404,
        message: "Parent page not found in this hub",
      });
    }
    expect(parentOf("guides")).toBeNull();
  });

  it("refuses to move a page that is not a page of the hub", async () => {
    const { api, hub } = hubWithATree();

    await expect(api.pages.update(hub.id, "elsewhere", { parent_id: null })).rejects.toMatchObject({ status: 404 });
  });

  it("refuses to move a deleted page or a page deleted with it, under a page in view or to the top, and moves nothing", async () => {
    const { api, hub, parentOf } = hubWithATree();
    await api.pages.remove(hub.id, "backend");

    for (const gone of ["backend", "migrations"]) {
      for (const parent_id of ["roadmap", null]) {
        await expect(api.pages.update(hub.id, gone, { parent_id })).rejects.toMatchObject({
          status: 404,
          message: "Page not found",
        });
      }
    }
    expect([parentOf("backend"), parentOf("migrations")]).toEqual(["guides", "backend"]);
  });

  it("refuses a move with a title and content and saves neither", async () => {
    const { api, hub } = hubWithATree();

    await expect(api.pages.update(hub.id, "guides", { title: "Renamed", parent_id: "migrations" })).rejects.toMatchObject({
      status: 400,
    });
    expect(api.state.pages.find((p) => p.id === "guides")!.title).toBe("guides");
  });
});
