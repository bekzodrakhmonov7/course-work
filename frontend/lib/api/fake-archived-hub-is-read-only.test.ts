import { describe, expect, it } from "vitest";
import { createFakeApi, fakeHub, fakeMembership, fakePage, fakeUser, fakeVersion } from "./fake";

/**
 * The hub "Docs" with a hub administrator, an editor, a viewer, an outsider and a system administrator
 * who is not a member. It holds a page the editor created, in two versions with an attachment.
 */
async function hubWithContent() {
  const hubAdministrator = fakeUser({ email: "lead@example.com" });
  const editor = fakeUser({ email: "editor@example.com" });
  const viewer = fakeUser({ email: "viewer@example.com" });
  const outsider = fakeUser({ email: "out@example.com" });
  const systemAdministrator = fakeUser({ email: "root@example.com", role: "admin" });
  const hub = fakeHub({ name: "Docs" });
  const page = fakePage({
    hub_id: hub.id,
    title: "Doc",
    content: "<p>second</p>",
    latest_version_number: 2,
    created_by_id: editor.id,
  });
  const first = fakeVersion({ page_id: page.id, version_number: 1, content: "<p>original</p>", is_latest: false });
  const second = fakeVersion({ page_id: page.id, version_number: 2, content: "<p>second</p>" });
  const api = createFakeApi({
    users: [hubAdministrator, editor, viewer, outsider, systemAdministrator],
    hubs: [hub],
    pages: [page],
    versions: [first, second],
    members: [
      fakeMembership(hub.id, hubAdministrator.id, "admin"),
      fakeMembership(hub.id, editor.id, "editor"),
      fakeMembership(hub.id, viewer.id, "viewer"),
    ],
  });
  const as = (user: typeof outsider) => {
    api.state.currentUser = user;
    return api;
  };
  const attachment = await as(editor).attachments.upload(hub.id, page.id, new File(["notes"], "notes.txt", { type: "text/plain" }));
  // The worker has indexed it.
  api.makeCurrent();
  /** Every change of a page or an attachment the client can ask for, by name, as a request not yet sent. */
  const changes = (): Record<string, () => Promise<unknown>> => ({
    "creating a page": () => api.pages.create(hub.id, { title: "New" }),
    "saving a page": () => api.pages.update(hub.id, page.id, { title: "Doc", content: "<p>third</p>" }),
    "restoring a version": () => api.pages.restoreVersion(hub.id, page.id, first.id),
    "uploading an attachment": () =>
      api.attachments.upload(hub.id, page.id, new File(["more"], "more.txt", { type: "text/plain" })),
    "deleting an attachment": () => api.attachments.remove(hub.id, page.id, attachment.id),
    "deleting a page": () => api.pages.remove(hub.id, page.id),
  });
  return { api, as, hub, page, first, attachment, changes, hubAdministrator, editor, viewer, outsider, systemAdministrator };
}

describe("the fake API in an archived hub", () => {
  it("refuses an editor and a hub administrator every change of a page or an attachment, as the server does", async () => {
    const { api, as, hub, page, changes, hubAdministrator, editor, systemAdministrator } = await hubWithContent();
    await as(systemAdministrator).hubs.archive(hub.id);

    for (const user of [editor, hubAdministrator]) {
      as(user);
      for (const [name, change] of Object.entries(changes())) {
        await expect(change(), name).rejects.toMatchObject({
          status: 403,
          kind: "forbidden",
          message: "Hub is read-only",
        });
      }
    }

    expect(api.state.pages).toEqual([page]);
    expect(page.content).toBe("<p>second</p>");
    expect(api.state.versions).toHaveLength(2);
    expect(api.state.attachments).toHaveLength(1);
  });

  it("refuses a viewer and someone who is not a member as in any hub, the hub role first", async () => {
    const { as, hub, changes, viewer, outsider, systemAdministrator } = await hubWithContent();
    await as(systemAdministrator).hubs.archive(hub.id);

    for (const [user, message] of [
      [viewer, "Insufficient hub role"],
      [outsider, "Hub access required"],
      // The global role gives nothing inside a hub, archived or not.
      [systemAdministrator, "Hub access required"],
    ] as const) {
      as(user);
      for (const [name, change] of Object.entries(changes())) {
        await expect(change(), name).rejects.toMatchObject({ status: 403, message });
      }
    }
  });

  it("still gives every member the pages, the versions, the bytes of an attachment and its attachment versions", async () => {
    const { as, hub, page, attachment, hubAdministrator, editor, viewer, systemAdministrator } = await hubWithContent();
    await as(systemAdministrator).hubs.archive(hub.id);

    for (const user of [hubAdministrator, editor, viewer]) {
      const api = as(user);
      expect(await api.pages.list(hub.id)).toEqual([page]);
      expect(await api.pages.get(hub.id, page.id)).toEqual(page);
      expect((await api.pages.versions(hub.id, page.id)).map((v) => v.version_number)).toEqual([1, 2]);
      expect((await api.attachments.download(hub.id, page.id, attachment.id)).type).toBe("text/plain");
      expect((await api.attachments.versions(hub.id, page.id, attachment.id)).map((v) => v.version_number)).toEqual([1]);
      expect((await api.attachments.downloadVersion(hub.id, page.id, attachment.id, 1)).type).toBe("text/plain");
    }
  });

  it("still lets a hub administrator add and remove members and change hub roles", async () => {
    const { api, as, hub, hubAdministrator, editor, viewer, outsider, systemAdministrator } = await hubWithContent();
    await as(systemAdministrator).hubs.archive(hub.id);
    as(hubAdministrator);

    await api.hubs.assignMember(hub.id, { user_id: outsider.id, role: "viewer" });
    await api.hubs.assignMember(hub.id, { user_id: editor.id, role: "viewer" });
    await api.hubs.removeMember(hub.id, viewer.id);

    const roles = Object.fromEntries((await api.hubs.listMembers(hub.id)).map((m) => [m.user_id, m.role]));
    expect(roles).toEqual({ [hubAdministrator.id]: "admin", [editor.id]: "viewer", [outsider.id]: "viewer" });
  });

  it("accepts every change again once the hub is brought back", async () => {
    const { api, as, hub, page, changes, editor, systemAdministrator } = await hubWithContent();
    await as(systemAdministrator).hubs.archive(hub.id);
    await as(systemAdministrator).hubs.bringBack(hub.id);
    as(editor);

    for (const change of Object.values(changes())) await change();

    expect((await api.pages.list(hub.id)).map((p) => p.title)).toEqual(["New"]);
    expect(page.content).toBe("<p>original</p>");
    expect(api.state.attachments.map((a) => a.filename)).toEqual(["more.txt"]);
  });
});
