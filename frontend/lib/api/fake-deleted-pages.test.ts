import { describe, expect, it, vi } from "vitest";
import { createFakeApi, fakeHub, fakeMembership, fakePage, fakeUser } from "./fake";

/**
 * The hub "Docs" with a hub administrator, the editors Ann and Boris, a viewer and an outsider; Ann's "Top" over
 * "Child", "Kept" beside.
 */
function hubWithPages() {
  const hubAdministrator = fakeUser({ email: "lead@example.com", full_name: "Lead" });
  const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
  const boris = fakeUser({ email: "boris@example.com", full_name: "Boris" });
  const viewer = fakeUser({ email: "viewer@example.com" });
  const outsider = fakeUser({ email: "out@example.com" });
  const hub = fakeHub({ name: "Docs" });
  const top = fakePage({ hub_id: hub.id, title: "Top", created_by_id: ann.id });
  const child = fakePage({ hub_id: hub.id, title: "Child", parent_id: top.id, created_by_id: ann.id });
  const kept = fakePage({ hub_id: hub.id, title: "Kept", created_by_id: ann.id });
  const api = createFakeApi({
    users: [hubAdministrator, ann, boris, viewer, outsider],
    hubs: [hub],
    pages: [top, child, kept],
    members: [
      fakeMembership(hub.id, hubAdministrator.id, "admin"),
      fakeMembership(hub.id, ann.id, "editor"),
      fakeMembership(hub.id, boris.id, "editor"),
      fakeMembership(hub.id, viewer.id, "viewer"),
    ],
  });
  const as = (user: typeof ann) => {
    api.state.currentUser = user;
    return api;
  };
  return { api, as, hub, top, child, hubAdministrator, ann, boris, viewer, outsider };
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

  it("lists the deletion to a hub administrator with its facts, and refuses a viewer and an outsider", async () => {
    const { api, as, hub, top, ann, viewer, outsider, hubAdministrator } = hubWithPages();
    const before = Date.now();
    await as(ann).pages.remove(hub.id, top.id);

    const [entry, ...others] = await as(hubAdministrator).deletedPages.list(hub.id);

    expect(others).toEqual([]);
    expect(entry).toMatchObject({ id: top.id, title: "Top", pages_under: 1, parent_is_deleted: false, deleted_with: null });
    expect(entry.deleted_by?.full_name).toBe("Ann");
    const days = (Date.parse(entry.restorable_until) - Date.parse(entry.deleted_at)) / 86_400_000;
    expect(days).toBe(30);
    expect(Date.parse(entry.deleted_at)).toBeGreaterThanOrEqual(before);
    for (const [user, message] of [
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

  it("refuses another editor who restores, and a hub administrator in an archived hub", async () => {
    const { api, as, hub, top, ann, boris, hubAdministrator } = hubWithPages();
    await as(ann).pages.remove(hub.id, top.id);

    await expect(as(boris).deletedPages.restore(hub.id, top.id)).rejects.toMatchObject({ status: 404 });
    hub.archived_at = new Date().toISOString();
    await expect(as(hubAdministrator).deletedPages.restore(hub.id, top.id)).rejects.toMatchObject({
      status: 403,
      message: "Hub is read-only",
    });
    expect(await api.deletedPages.list(hub.id)).toHaveLength(1);
  });

  it("lists and restores an editor's own deleted page to them, and nothing of it to another editor", async () => {
    const { api, as, hub, top, ann, boris } = hubWithPages();
    await as(ann).pages.remove(hub.id, top.id);

    expect(await as(boris).deletedPages.list(hub.id)).toEqual([]);
    expect((await as(ann).deletedPages.list(hub.id)).map((e) => e.title)).toEqual(["Top"]);
    await api.deletedPages.restore(hub.id, top.id);
    expect(await titles(api, hub.id)).toEqual(["Child", "Kept", "Top"]);
  });

  it("gives each editor their topmost page inside a deletion, and restores it alone to the top of the hub", async () => {
    const { api, as, hub, top, ann, boris, hubAdministrator } = hubWithPages();
    const budget = await as(boris).pages.create(hub.id, { title: "Budget", parent_id: top.id });
    await as(ann).pages.create(hub.id, { title: "Estimate", parent_id: budget.id });
    await api.pages.remove(hub.id, top.id);

    expect((await as(ann).deletedPages.list(hub.id)).map((e) => [e.title, e.deleted_with])).toEqual([["Top", null]]);
    const [entry, ...others] = await as(boris).deletedPages.list(hub.id);
    expect(others).toEqual([]);
    expect(entry).toMatchObject({ title: "Budget", deleted_with: "Top", pages_under: 1, parent_is_deleted: true });
    expect(entry.deleted_by?.full_name).toBe("Ann");

    expect((await api.deletedPages.restore(hub.id, budget.id)).parent_id).toBeNull();
    expect(await titles(api, hub.id)).toEqual(["Budget", "Estimate", "Kept"]);
    expect((await as(hubAdministrator).deletedPages.list(hub.id)).map((e) => [e.title, e.pages_under])).toEqual([["Top", 1]]);
  });

  it("reads a deleted page with the tree of the pages that would come back to those who may restore it, and to nobody else", async () => {
    const { api, as, hub, top, ann, boris, viewer, outsider, hubAdministrator } = hubWithPages();
    const budget = await as(boris).pages.create(hub.id, { title: "Budget", parent_id: top.id });
    await as(ann).pages.create(hub.id, { title: "Estimate", parent_id: budget.id });
    await api.pages.remove(hub.id, top.id);
    const tree = (nodes: { title: string; may_restore: boolean; child_pages: unknown[] }[]): unknown[] =>
      nodes.map((n) => [n.title, n.may_restore, tree(n.child_pages as typeof nodes)]);

    const read = await as(ann).deletedPages.get(hub.id, top.id);

    expect(read).toMatchObject({ id: top.id, title: "Top", content: top.content, attachments: [], deleted_with: null });
    expect(tree(read.child_pages)).toEqual([
      ["Budget", false, [["Estimate", true, []]]],
      ["Child", true, []],
    ]);
    expect(tree((await as(hubAdministrator).deletedPages.get(hub.id, top.id)).child_pages)).toEqual([
      ["Budget", true, [["Estimate", true, []]]],
      ["Child", true, []],
    ]);
    expect((await as(boris).deletedPages.get(hub.id, budget.id)).deleted_with).toBe("Top");
    await expect(as(boris).deletedPages.get(hub.id, top.id)).rejects.toMatchObject({ status: 404 });
    await expect(as(viewer).deletedPages.get(hub.id, top.id)).rejects.toMatchObject({ status: 404 });
    await expect(as(outsider).deletedPages.get(hub.id, top.id)).rejects.toMatchObject({ status: 403 });
  });

  it("serves an image of a deleted page to those who may restore it, and a document of it to nobody", async () => {
    const { api, as, hub, top, ann, boris, hubAdministrator } = hubWithPages();
    as(ann);
    const png = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
    const image = await api.attachments.upload(hub.id, top.id, new File([png], "pic.png", { type: "image/png" }));
    const document = await api.attachments.upload(hub.id, top.id, new File(["%PDF-1.4 pdf"], "a.pdf", { type: "application/pdf" }));
    await api.pages.remove(hub.id, top.id);

    for (const user of [ann, hubAdministrator]) {
      expect((await as(user).attachments.download(hub.id, top.id, image.id)).type).toBe("image/png");
      await expect(api.attachments.download(hub.id, top.id, document.id)).rejects.toMatchObject({ status: 404 });
    }
    await expect(as(boris).attachments.download(hub.id, top.id, image.id)).rejects.toMatchObject({ status: 404 });
  });

  it("refuses every route of the attachments of a deleted page but the image, and restores them with every version", async () => {
    const { api, as, hub, top, ann, hubAdministrator } = hubWithPages();
    as(ann);
    const notes = await api.attachments.upload(hub.id, top.id, new File(["first"], "notes.txt", { type: "text/plain" }));
    await api.attachments.upload(hub.id, top.id, new File(["second"], "notes.txt", { type: "text/plain" }));
    await api.pages.remove(hub.id, top.id);

    as(hubAdministrator);
    for (const refused of [
      api.attachments.list(hub.id, top.id),
      api.attachments.versions(hub.id, top.id, notes.id),
      api.attachments.downloadVersion(hub.id, top.id, notes.id, 1),
      api.attachments.upload(hub.id, top.id, new File(["third"], "notes.txt", { type: "text/plain" })),
      api.attachments.remove(hub.id, top.id, notes.id),
    ]) {
      await expect(refused).rejects.toMatchObject({ status: 404, message: "Page not found" });
    }

    await api.deletedPages.restore(hub.id, top.id);
    expect((await api.attachments.versions(hub.id, top.id, notes.id)).map((v) => v.version_number)).toEqual([2, 1]);
    const first = await api.attachments.downloadVersion(hub.id, top.id, notes.id, 1);
    // Its own bytes, not those of the current version: "first", not "second".
    expect(first.size).toBe("first".length);
  });

  it("erases with a page past its time every version of its attachments and their bytes", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    try {
      vi.setSystemTime(new Date("2026-11-01T10:00:00Z"));
      const { api, as, hub, top, hubAdministrator } = hubWithPages();
      as(hubAdministrator);
      const notes = await api.attachments.upload(hub.id, top.id, new File(["first"], "notes.txt", { type: "text/plain" }));
      await api.attachments.upload(hub.id, top.id, new File(["second"], "notes.txt", { type: "text/plain" }));
      await api.pages.remove(hub.id, top.id);
      vi.setSystemTime(new Date("2026-12-01T10:00:00Z"));

      await api.deletedPages.list(hub.id);

      expect(api.state.attachments).toEqual([]);
      expect(api.state.attachmentVersions[notes.id]).toBeUndefined();
      expect(Object.keys(api.state.attachmentBytes)).toEqual([]);
    } finally {
      vi.useRealTimers();
    }
  });

  it("erases in passing the deleted pages whose time has passed, so a page under one stands at the top of the hub", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    try {
      vi.setSystemTime(new Date("2026-11-01T10:00:00Z"));
      const { api, as, hub, top, child, hubAdministrator } = hubWithPages();
      as(hubAdministrator);
      await api.pages.remove(hub.id, child.id);
      // The period is shortened, then the page over it is deleted too.
      api.state.restorableDays = 1;
      await api.pages.remove(hub.id, top.id);
      vi.setSystemTime(new Date("2026-11-03T10:00:00Z"));

      const entries = await api.deletedPages.list(hub.id);

      expect(entries.map((e) => [e.title, e.parent_is_deleted])).toEqual([["Child", false]]);
      expect(api.state.pages.map((p) => p.title)).not.toContain("Top");
      expect(api.state.deletions).toHaveLength(1);
      expect((await api.deletedPages.restore(hub.id, child.id)).parent_id).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("lists and restores a page a hub administrator deleted to no editor, its creator included", async () => {
    const { as, hub, top, ann, hubAdministrator } = hubWithPages();
    await as(hubAdministrator).pages.remove(hub.id, top.id);

    expect(await as(ann).deletedPages.list(hub.id)).toEqual([]);
    await expect(as(ann).deletedPages.restore(hub.id, top.id)).rejects.toMatchObject({ status: 404 });
  });
});

describe("the fake API refuses a move as the server does", () => {
  it("refuses a parent that is deleted or missing, and leaves the page where it was", async () => {
    const { api, as, hub, top, ann } = hubWithPages();
    const kept = api.state.pages.find((p) => p.title === "Kept")!;
    await as(ann).pages.remove(hub.id, top.id);

    for (const parentId of [top.id, "page-nowhere"]) {
      await expect(api.pages.update(hub.id, kept.id, { parent_id: parentId })).rejects.toMatchObject({
        status: 404,
        message: "Parent page not found in this hub",
      });
    }
    expect((await api.pages.get(hub.id, kept.id)).parent_id).toBeNull();
  });

  it("refuses putting a page under itself or under a page below it", async () => {
    const { api, as, hub, top, child, ann } = hubWithPages();
    as(ann);

    await expect(api.pages.update(hub.id, top.id, { parent_id: top.id })).rejects.toMatchObject({
      status: 400,
      message: "A page cannot be its own parent",
    });
    await expect(api.pages.update(hub.id, top.id, { parent_id: child.id })).rejects.toMatchObject({
      status: 400,
      message: "Cannot set a descendant page as parent",
    });
    expect((await api.pages.get(hub.id, top.id)).parent_id).toBeNull();
  });
});
