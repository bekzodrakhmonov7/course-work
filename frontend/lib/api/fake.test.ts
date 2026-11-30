import { afterEach, describe, expect, it, vi } from "vitest";
import { createFakeApi, fakeHub, fakeInvitation, fakeMembership, fakePage, fakeUser } from "./fake";

/** A blob's bytes as text. FileReader, since jsdom's Blob has no `text()`. */
function textOf(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as string);
    reader.onerror = () => reject(reader.error);
    reader.readAsText(blob);
  });
}

describe("createFakeApi", () => {
  it("behaves like the real client for the common page flow", async () => {
    const user = fakeUser({ email: "a@b.c" });
    const hub = fakeHub({ name: "Docs" });
    const api = createFakeApi({
      users: [user],
      hubs: [hub],
      members: [fakeMembership(hub.id, user.id, "editor")],
      currentUser: user,
    });

    const page = await api.pages.create(hub.id, { title: "Intro", content: "<p>hi</p>" });
    // The list of pages carries no index status.
    expect(await api.pages.list(hub.id)).toEqual([{ ...page, index_status: undefined }]);

    await api.pages.update(hub.id, page.id, { title: "Intro 2" });
    expect((await api.pages.get(hub.id, page.id)).title).toBe("Intro 2");

    await api.pages.remove(hub.id, page.id);
    await expect(api.pages.get(hub.id, page.id)).rejects.toMatchObject({ kind: "not_found" });
  });

  it("puts a new page under the parent page it was given, and refuses a parent page that is not a page of the hub", async () => {
    const user = fakeUser();
    const hub = fakeHub({ name: "Docs" });
    const other = fakeHub({ name: "Other" });
    const guides = fakePage({ hub_id: hub.id, title: "Guides" });
    const elsewhere = fakePage({ hub_id: other.id, title: "Elsewhere" });
    const api = createFakeApi({
      users: [user],
      hubs: [hub, other],
      pages: [guides, elsewhere],
      members: [fakeMembership(hub.id, user.id, "editor")],
      currentUser: user,
    });

    const child = await api.pages.create(hub.id, { title: "Setup", content: "", parent_id: guides.id });
    expect((await api.pages.get(hub.id, child.id)).parent_id).toBe(guides.id);

    await expect(api.pages.create(hub.id, { title: "Lost", parent_id: elsewhere.id })).rejects.toMatchObject({
      status: 404,
      message: "Parent page not found in this hub",
    });
    await expect(api.pages.create(hub.id, { title: "Lost", parent_id: "no-such-page" })).rejects.toMatchObject({ status: 404 });
    expect((await api.pages.list(hub.id)).map((p) => p.title)).toEqual(["Guides", "Setup"]);
  });

  it("rejects everything but auth when signed out, and signs in with the seeded password", async () => {
    const user = fakeUser({ email: "a@b.c" });
    const api = createFakeApi({ users: [user], hubs: [fakeHub()] });

    await expect(api.hubs.list()).rejects.toMatchObject({ kind: "unauthorized" });
    await expect(api.auth.signIn({ email: "a@b.c", password: "wrong" })).rejects.toMatchObject({ kind: "unauthorized" });

    const result = await api.auth.signIn({ email: "a@b.c", password: "password" });
    expect(result.user).toMatchObject(user);
    expect(await api.auth.me()).toMatchObject(user);
    expect(await api.hubs.list()).toEqual([]);
  });

  it("asks who is signed in of the browser's session, and signing out ends it, also when there is none", async () => {
    const user = fakeUser({ email: "a@b.c" });
    const api = createFakeApi({ users: [user] });

    await expect(api.auth.me()).rejects.toMatchObject({ kind: "unauthorized" });
    await api.auth.signIn({ email: "a@b.c", password: "password" });
    expect(await api.auth.me()).toMatchObject(user);

    await api.auth.signOut();
    await expect(api.auth.me()).rejects.toMatchObject({ kind: "unauthorized" });
    await expect(api.hubs.list()).rejects.toMatchObject({ kind: "unauthorized" });
    await expect(api.auth.signOut()).resolves.toBeUndefined();
  });

  it("ends the browser's session with a reset of its user's password, and leaves another user's as it is", async () => {
    const nina = fakeUser({ email: "nina@example.com" });
    const omar = fakeUser({ email: "omar@example.com" });
    const api = createFakeApi({ users: [nina, omar], resetTokens: { "for-nina": nina.id, "for-omar": omar.id } });
    await api.auth.signIn({ email: "nina@example.com", password: "password" });

    await api.auth.resetPassword({ token: "for-omar", password: "a-newly-chosen-password" });
    expect(await api.auth.me()).toMatchObject({ id: nina.id });

    await api.auth.resetPassword({ token: "for-nina", password: "another-chosen-password" });
    await expect(api.auth.me()).rejects.toMatchObject({ kind: "unauthorized" });
  });

  it("changes the password only with the right current one, and refuses an unsafe new one", async () => {
    const user = fakeUser({ email: "zed@b.c" });
    const api = createFakeApi({ users: [user], currentUser: user, unsafePasswords: ["QwertyUiop123"] });

    await expect(
      api.auth.changePassword({ current_password: "wrong", new_password: "copper-window-harvest" })
    ).rejects.toMatchObject({ status: 400, code: "wrong_current_password" });
    await expect(
      api.auth.changePassword({ current_password: "password", new_password: "QwertyUiop123" })
    ).rejects.toMatchObject({ status: 422, code: "password_refused", requirement: "unsafe" });
    await expect(
      api.auth.changePassword({ current_password: "password", new_password: "short" })
    ).rejects.toMatchObject({ status: 422, code: "password_refused", requirement: "too_short" });

    await api.auth.changePassword({ current_password: "password", new_password: "copper-window-harvest" });

    await expect(api.auth.signIn({ email: "zed@b.c", password: "password" })).rejects.toMatchObject({ kind: "unauthorized" });
    expect((await api.auth.signIn({ email: "zed@b.c", password: "copper-window-harvest" })).user).toMatchObject(user);
  });

  it("streams the scripted chat reply", async () => {
    const user = fakeUser();
    const api = createFakeApi({
      users: [user],
      currentUser: user,
      chatReplies: [{ type: "sentence", content: "42", quote_numbers: [1], quotes: [] }, { type: "done" }],
    });
    const session = await api.chat.createSession({ title: null, hub_id: "hub-1" });

    const events = [];
    for await (const e of api.chat.sendMessage(session.id, { content: "answer?" })) events.push(e);

    expect(events.map((e) => e.type)).toEqual(["sentence", "done"]);
    expect((await api.chat.getSession(session.id)).messages).toHaveLength(1);
  });

  it("refuses a chat session a title that is empty or over 255 characters, as the server does", async () => {
    const user = fakeUser();
    const api = createFakeApi({ users: [user], currentUser: user });
    const session = await api.chat.createSession({ title: "Kept", hub_id: "hub-1" });

    for (const title of ["", "   ", "x".repeat(256)]) {
      await expect(api.chat.renameSession(session.id, title)).rejects.toMatchObject({ status: 422 });
    }

    expect((await api.chat.getSession(session.id)).title).toBe("Kept");
    expect(await api.chat.renameSession(session.id, "x".repeat(255))).toMatchObject({ title: "x".repeat(255) });
  });

  it("renames a chat session, keeping the title without the spaces around it, and finds no session to rename that is not there", async () => {
    const user = fakeUser();
    const api = createFakeApi({ users: [user], currentUser: user });
    const session = await api.chat.createSession({ title: "Before", hub_id: "hub-1" });

    expect(await api.chat.renameSession(session.id, "  After ")).toMatchObject({ id: session.id, title: "After" });

    expect((await api.chat.listSessions("hub-1")).map((s) => s.title)).toEqual(["After"]);
    await expect(api.chat.renameSession("missing", "After")).rejects.toMatchObject({ kind: "not_found" });
  });
});

describe("createFakeApi: who may do what, as the server decides it", () => {
  const FORBIDDEN = { kind: "forbidden" };

  /** A hub with a hub administrator whose global role is `user`, a system administrator outside it, and an outsider. */
  function hubWithItsHubAdministrator() {
    const hubAdministrator = fakeUser({ email: "lead@example.com" });
    const systemAdministrator = fakeUser({ email: "root@example.com", role: "admin" });
    const outsider = fakeUser({ email: "out@example.com" });
    const hub = fakeHub({ name: "Docs" });
    const api = createFakeApi({ users: [hubAdministrator, systemAdministrator, outsider], hubs: [hub] });
    api.state.members.push(fakeMembership(hub.id, hubAdministrator.id, "admin"));
    const as = (user: typeof outsider) => {
      api.state.currentUser = user;
      return api;
    };
    return { api, hub, hubAdministrator, systemAdministrator, outsider, as };
  }

  it("answers a member's hub role and refuses a non-member, a system administrator included", async () => {
    const { hub, hubAdministrator, systemAdministrator, outsider, as } = hubWithItsHubAdministrator();

    expect(await as(hubAdministrator).hubs.myRole(hub.id)).toEqual({ role: "admin" });
    await expect(as(outsider).hubs.myRole(hub.id)).rejects.toMatchObject(FORBIDDEN);
    await expect(as(systemAdministrator).hubs.myRole(hub.id)).rejects.toMatchObject(FORBIDDEN);
  });

  it("lists the hubs the caller is a member of, whatever their global role", async () => {
    const { hub, hubAdministrator, systemAdministrator, as } = hubWithItsHubAdministrator();

    expect(await as(hubAdministrator).hubs.list()).toEqual([hub]);
    expect(await as(systemAdministrator).hubs.list()).toEqual([]);
  });

  it("keeps the user list, the hub directory, hub creation and naming a hub administrator to system administrators", async () => {
    const { hub, hubAdministrator, systemAdministrator, as } = hubWithItsHubAdministrator();

    const api = as(hubAdministrator);
    await expect(api.users.list()).rejects.toMatchObject(FORBIDDEN);
    await expect(api.hubs.directory()).rejects.toMatchObject(FORBIDDEN);
    await expect(api.hubs.create({ name: "New", hub_administrator_id: hubAdministrator.id })).rejects.toMatchObject(FORBIDDEN);
    await expect(api.hubs.nameHubAdministrator(hub.id, hubAdministrator.id)).rejects.toMatchObject(FORBIDDEN);
    expect(api.state.hubs).toEqual([hub]);

    as(systemAdministrator);
    expect(await api.users.list()).toHaveLength(3);
    expect((await api.hubs.directory()).map((h) => h.name)).toEqual(["Docs"]);
    const created = await api.hubs.create({ name: "New", hub_administrator_id: hubAdministrator.id });
    // The creator named someone else, so the new hub is not among their own.
    expect(await api.hubs.list()).toEqual([]);
    expect((await as(hubAdministrator).hubs.list()).map((h) => h.id)).toEqual([hub.id, created.id]);
  });

  it("lets a system administrator who is not a member archive a hub and bring it back, and tells who archived it and when", async () => {
    const { hub, hubAdministrator, systemAdministrator, as } = hubWithItsHubAdministrator();
    const notArchived = {
      id: hub.id,
      name: "Docs",
      description: null,
      has_active_hub_administrator: true,
      archived_at: null,
      archived_by_name: null,
      policy: "local_only",
      embedding_model: { provider: "local", name: "bge-m3" },
    };
    expect(await as(systemAdministrator).hubs.directory()).toEqual([notArchived]);

    const archived = await as(systemAdministrator).hubs.archive(hub.id);

    expect(archived).toEqual({ ...notArchived, archived_at: expect.any(String), archived_by_name: "Someone" });
    expect(await as(systemAdministrator).hubs.directory()).toEqual([archived]);
    // The member's list of hubs and the hub itself say since when, and not who.
    expect(await as(hubAdministrator).hubs.list()).toEqual([{ ...hub, archived_at: archived.archived_at }]);
    expect(await as(hubAdministrator).hubs.get(hub.id)).toEqual({
      ...hub,
      archived_at: archived.archived_at,
      without_embedding_model: false,
      policy: "local_only",
    });

    expect(await as(systemAdministrator).hubs.bringBack(hub.id)).toEqual(notArchived);
    expect(await as(systemAdministrator).hubs.directory()).toEqual([notArchived]);
    expect((await as(hubAdministrator).hubs.get(hub.id)).archived_at).toBeNull();
  });

  it("refuses archiving and bringing back to a hub administrator and to a user with no hub role", async () => {
    const { hub, hubAdministrator, systemAdministrator, outsider, as } = hubWithItsHubAdministrator();

    for (const user of [hubAdministrator, outsider]) {
      await expect(as(user).hubs.archive(hub.id)).rejects.toMatchObject(FORBIDDEN);
    }
    await as(systemAdministrator).hubs.archive(hub.id);
    for (const user of [hubAdministrator, outsider]) {
      await expect(as(user).hubs.bringBack(hub.id)).rejects.toMatchObject(FORBIDDEN);
    }
    expect((await as(systemAdministrator).hubs.directory())[0].archived_at).not.toBeNull();
  });

  it("refuses archiving an archived hub, bringing back one that is not archived, and either for an unknown hub", async () => {
    const { hub, systemAdministrator, as } = hubWithItsHubAdministrator();
    const api = as(systemAdministrator);

    await expect(api.hubs.bringBack(hub.id)).rejects.toMatchObject({ status: 409, message: "This hub is not archived." });
    await api.hubs.archive(hub.id);
    await expect(api.hubs.archive(hub.id)).rejects.toMatchObject({ status: 409, message: "This hub is already archived." });
    await expect(api.hubs.archive("no-such-hub")).rejects.toMatchObject({ kind: "not_found" });
    await expect(api.hubs.bringBack("no-such-hub")).rejects.toMatchObject({ kind: "not_found" });
  });

  it("lets only a hub administrator see the members and give hub roles", async () => {
    const { hub, hubAdministrator, systemAdministrator, outsider, as } = hubWithItsHubAdministrator();

    await as(hubAdministrator).hubs.assignMember(hub.id, { user_id: outsider.id, role: "editor" });
    expect((await as(hubAdministrator).hubs.listMembers(hub.id)).map((m) => m.role)).toEqual(["admin", "editor"]);

    // An editor is a member but not a hub administrator; a system administrator is not even a member.
    for (const user of [outsider, systemAdministrator]) {
      await expect(as(user).hubs.listMembers(hub.id)).rejects.toMatchObject(FORBIDDEN);
      await expect(
        as(user).hubs.assignMember(hub.id, { user_id: user.id, role: "admin" })
      ).rejects.toMatchObject(FORBIDDEN);
    }
  });

  it("adds a member by exact email address, compared as signing in compares it, and lists members with name and address", async () => {
    const { hub, hubAdministrator, outsider, as } = hubWithItsHubAdministrator();
    const api = as(hubAdministrator);

    const added = await api.hubs.assignMember(hub.id, { email: "Out@Example.com", role: "editor" });

    expect(added).toMatchObject({ user_id: outsider.id, role: "editor", email: "out@example.com", full_name: "Someone" });
    expect((await api.hubs.listMembers(hub.id)).map((m) => [m.email, m.full_name, m.role])).toEqual([
      ["lead@example.com", "Someone", "admin"],
      ["out@example.com", "Someone", "editor"],
    ]);
  });

  it("refuses an address that belongs to no user, a deactivated user, and anyone but a hub administrator", async () => {
    const { hub, hubAdministrator, systemAdministrator, outsider, as } = hubWithItsHubAdministrator();
    const api = as(hubAdministrator);

    for (const email of ["nobody@example.com", "out@example", "out"]) {
      await expect(api.hubs.assignMember(hub.id, { email, role: "viewer" })).rejects.toMatchObject({
        status: 404,
        message: "No user has this email address.",
      });
    }
    outsider.is_active = false;
    await expect(api.hubs.assignMember(hub.id, { email: "out@example.com", role: "viewer" })).rejects.toMatchObject({
      status: 400,
      message: "A deactivated user cannot be added to a hub.",
    });
    await expect(api.hubs.assignMember(hub.id, { user_id: outsider.id, role: "viewer" })).rejects.toMatchObject({
      status: 400,
      message: "A deactivated user cannot be added to a hub.",
    });
    outsider.is_active = true;
    // Refused before the address is looked at, a system administrator who is not a member included.
    for (const user of [outsider, systemAdministrator]) {
      await expect(
        as(user).hubs.assignMember(hub.id, { email: "nobody@example.com", role: "viewer" })
      ).rejects.toMatchObject(FORBIDDEN);
    }
    expect(api.state.members.map((m) => m.user_id)).toEqual([hubAdministrator.id]);
  });

  it("keeps the last active hub administrator's role when their own address is given another one", async () => {
    const { hub, hubAdministrator, as } = hubWithItsHubAdministrator();

    await expect(
      as(hubAdministrator).hubs.assignMember(hub.id, { email: "lead@example.com", role: "viewer" })
    ).rejects.toMatchObject({ status: 400 });
    expect(await as(hubAdministrator).hubs.myRole(hub.id)).toEqual({ role: "admin" });
  });

  it("refuses to take the role from the hub's last active hub administrator", async () => {
    const { hub, hubAdministrator, outsider, as } = hubWithItsHubAdministrator();
    const api = as(hubAdministrator);
    const stepDown = () => api.hubs.assignMember(hub.id, { user_id: hubAdministrator.id, role: "editor" });

    await expect(stepDown()).rejects.toMatchObject({
      status: 400,
      message: "This is the hub's last active hub administrator. Name another hub administrator first.",
    });

    // A deactivated second hub administrator does not count; an active one does.
    await api.hubs.assignMember(hub.id, { user_id: outsider.id, role: "admin" });
    outsider.is_active = false;
    await expect(stepDown()).rejects.toMatchObject({ status: 400 });
    outsider.is_active = true;
    expect((await stepDown()).role).toBe("editor");
  });

  it("lets only a hub administrator remove a member, and the removed one is out of the hub", async () => {
    const { hub, hubAdministrator, systemAdministrator, outsider, as } = hubWithItsHubAdministrator();
    await as(hubAdministrator).hubs.assignMember(hub.id, { user_id: outsider.id, role: "editor" });

    // Neither the member themselves nor a system administrator outside the hub removes anyone.
    for (const user of [outsider, systemAdministrator]) {
      await expect(as(user).hubs.removeMember(hub.id, outsider.id)).rejects.toMatchObject(FORBIDDEN);
    }

    await as(hubAdministrator).hubs.removeMember(hub.id, outsider.id);

    expect((await as(hubAdministrator).hubs.listMembers(hub.id)).map((m) => m.user_id)).toEqual([hubAdministrator.id]);
    expect(await as(outsider).hubs.list()).toEqual([]);
    await expect(as(outsider).hubs.myRole(hub.id)).rejects.toMatchObject(FORBIDDEN);
    await expect(as(hubAdministrator).hubs.removeMember(hub.id, outsider.id)).rejects.toMatchObject({ status: 404 });
  });

  it("gives an attachment's bytes to a member of the hub only, and to a removed one no more", async () => {
    const { hub, hubAdministrator, systemAdministrator, outsider, as } = hubWithItsHubAdministrator();
    const page = await as(hubAdministrator).pages.create(hub.id, { title: "Plan", content: "" });
    const png = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]);
    const file = new File([png], "pic.png", { type: "image/png" });
    const image = await as(hubAdministrator).attachments.upload(hub.id, page.id, file);
    await as(hubAdministrator).hubs.assignMember(hub.id, { user_id: outsider.id, role: "viewer" });

    // An image comes as a blob of its own type, fetched with the session like any other attachment.
    expect((await as(outsider).attachments.download(hub.id, page.id, image.id)).type).toBe("image/png");
    await expect(as(systemAdministrator).attachments.download(hub.id, page.id, image.id)).rejects.toMatchObject(FORBIDDEN);

    await as(hubAdministrator).hubs.removeMember(hub.id, outsider.id);

    await expect(as(outsider).attachments.download(hub.id, page.id, image.id)).rejects.toMatchObject(FORBIDDEN);
  });

  it("lists a page's attachments, newest first, to the hub's members and to nobody else", async () => {
    const { api, hub, hubAdministrator, systemAdministrator, outsider, as } = hubWithItsHubAdministrator();
    const page = await as(hubAdministrator).pages.create(hub.id, { title: "Plan", content: "" });
    const other = await as(hubAdministrator).pages.create(hub.id, { title: "Other", content: "" });
    const older = await as(hubAdministrator).attachments.upload(hub.id, page.id, new File(["a"], "a.txt"));
    const newer = await as(hubAdministrator).attachments.upload(hub.id, page.id, new File(["b"], "b.txt"));
    await as(hubAdministrator).attachments.upload(hub.id, other.id, new File(["c"], "c.txt"));
    api.state.attachments.find((a) => a.id === older.id)!.created_at = "2026-11-01T09:00:00Z";
    api.state.attachments.find((a) => a.id === newer.id)!.created_at = "2026-11-02T09:00:00Z";
    // A viewer is served them once the worker has made them current.
    api.makeCurrent();
    await as(hubAdministrator).hubs.assignMember(hub.id, { user_id: outsider.id, role: "viewer" });

    expect((await as(outsider).attachments.list(hub.id, page.id)).map((a) => a.filename)).toEqual(["b.txt", "a.txt"]);

    await as(hubAdministrator).hubs.removeMember(hub.id, outsider.id);
    for (const user of [outsider, systemAdministrator]) {
      await expect(as(user).attachments.list(hub.id, page.id)).rejects.toMatchObject(FORBIDDEN);
    }
  });

  it("says of each attachment whether its attachment type is searchable, as the server does", async () => {
    const { hub, hubAdministrator, as } = hubWithItsHubAdministrator();
    const page = await as(hubAdministrator).pages.create(hub.id, { title: "Plan", content: "" });
    const files = [
      new File(["%PDF-1.4\npdf bytes"], "report.pdf"),
      new File(["# Tea"], "notes.md"),
      new File(["tea: oolong\n"], "config.yml"),
      new File(["{\\rtf1\\ansi Oolong.}"], "letter.rtf"),
      new File([new Uint8Array([0xd0, 0xcf, 0x11, 0xe0, 0xa1, 0xb1, 0x1a, 0xe1])], "letter.doc"),
      new File([new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])], "scan.png"),
    ];

    const uploaded = [];
    for (const file of files) uploaded.push(await as(hubAdministrator).attachments.upload(hub.id, page.id, file));

    const searchable = { "report.pdf": true, "notes.md": true, "config.yml": true, "letter.rtf": false, "letter.doc": false, "scan.png": false };
    expect(Object.fromEntries(uploaded.map((a) => [a.filename, a.is_searchable]))).toEqual(searchable);
    const listed = await as(hubAdministrator).attachments.list(hub.id, page.id);
    expect(Object.fromEntries(listed.map((a) => [a.filename, a.is_searchable]))).toEqual(searchable);
  });

  it("keeps an uploaded attachment as one current version, which members list and fetch and nobody else", async () => {
    const { api, hub, hubAdministrator, systemAdministrator, outsider, as } = hubWithItsHubAdministrator();
    const page = await as(hubAdministrator).pages.create(hub.id, { title: "Plan", content: "" });
    const file = new File(["%PDF-1.4\npdf bytes"], "report.pdf", { type: "application/pdf" });
    const report = await as(hubAdministrator).attachments.upload(hub.id, page.id, file);
    await as(hubAdministrator).hubs.assignMember(hub.id, { user_id: outsider.id, role: "viewer" });

    // Current once the worker has indexed it.
    expect(report).toMatchObject({ version_count: 1, current_version_number: null });
    api.makeCurrent();
    const [version, ...others] = await as(outsider).attachments.versions(hub.id, page.id, report.id);
    expect(others).toEqual([]);
    expect(version).toMatchObject({ version_number: 1, file_size: file.size, is_current: true });
    expect(version.uploaded_by_name).toBe(hubAdministrator.full_name);
    expect((await as(outsider).attachments.downloadVersion(hub.id, page.id, report.id, 1)).type).toBe("application/pdf");
    await expect(as(outsider).attachments.downloadVersion(hub.id, page.id, report.id, 2)).rejects.toMatchObject({
      status: 404,
      message: "Attachment version not found",
    });

    await as(hubAdministrator).hubs.removeMember(hub.id, outsider.id);
    for (const user of [outsider, systemAdministrator]) {
      await expect(as(user).attachments.versions(hub.id, page.id, report.id)).rejects.toMatchObject(FORBIDDEN);
      await expect(as(user).attachments.downloadVersion(hub.id, page.id, report.id, 1)).rejects.toMatchObject(FORBIDDEN);
    }
  });

  it("refuses an upload, and so a new version, to a viewer and to someone who is not a member, as the server does", async () => {
    const { hub, hubAdministrator, systemAdministrator, outsider, as } = hubWithItsHubAdministrator();
    const page = await as(hubAdministrator).pages.create(hub.id, { title: "Plan", content: "" });
    let who = hubAdministrator;
    const upload = (name: string) => as(who).attachments.upload(hub.id, page.id, new File(["text"], name));
    await upload("notes.txt");

    // Someone who is not a member, a system administrator included, is refused by membership.
    for (const user of [outsider, systemAdministrator]) {
      who = user;
      await expect(upload("notes.txt")).rejects.toMatchObject({ status: 403, message: "Hub access required" });
    }
    // A viewer is refused by their hub role: a new name and a name the page has alike.
    await as(hubAdministrator).hubs.assignMember(hub.id, { user_id: outsider.id, role: "viewer" });
    who = outsider;
    for (const name of ["minutes.txt", "notes.txt"]) {
      await expect(upload(name)).rejects.toMatchObject({ status: 403, message: "Insufficient hub role" });
    }

    const [notes, ...others] = await as(hubAdministrator).attachments.list(hub.id, page.id);
    expect(others).toEqual([]);
    expect(notes).toMatchObject({ filename: "notes.txt", version_count: 1 });
  });

  it("keeps the bytes of each attachment version: the attachment's own route gives the current one's", async () => {
    const { hub, hubAdministrator, as } = hubWithItsHubAdministrator();
    const api = as(hubAdministrator);
    const page = await api.pages.create(hub.id, { title: "Plan", content: "" });
    const first = await api.attachments.upload(hub.id, page.id, new File(["%PDF-1.4\nfirst"], "report.pdf"));
    await api.attachments.upload(hub.id, page.id, new File(["%PDF-1.4\nsecond"], "Report.PDF"));

    expect(await textOf(await api.attachments.downloadVersion(hub.id, page.id, first.id, 1))).toBe("%PDF-1.4\nfirst");
    expect(await textOf(await api.attachments.downloadVersion(hub.id, page.id, first.id, 2))).toBe("%PDF-1.4\nsecond");
    const current = await api.attachments.download(hub.id, page.id, first.id);
    expect(await textOf(current)).toBe("%PDF-1.4\nsecond");
    // As the server stores it: the type its name tells, whatever the browser gave the file.
    expect(current.type).toBe("application/pdf");
  });

  it("deletes an attachment with every version for an editor and a hub administrator, and refuses everyone else as the server does", async () => {
    const { hub, hubAdministrator, systemAdministrator, outsider, as } = hubWithItsHubAdministrator();
    const editor = fakeUser({ email: "editor@example.com" });
    as(hubAdministrator).state.users.push(editor);
    await as(hubAdministrator).hubs.assignMember(hub.id, { user_id: editor.id, role: "editor" });
    await as(hubAdministrator).hubs.assignMember(hub.id, { user_id: outsider.id, role: "viewer" });
    const page = await as(editor).pages.create(hub.id, { title: "Plan", content: "" });
    const upload = (name: string) => as(editor).attachments.upload(hub.id, page.id, new File(["text"], name));
    const [notes, minutes] = [await upload("notes.txt"), await upload("minutes.txt")];
    const listed = async () => (await as(editor).attachments.list(hub.id, page.id)).map((a) => a.filename).sort();

    // A viewer is refused by their hub role; someone who is not a member, a system administrator included, by
    // membership; nobody signed in, by the session.
    await expect(as(outsider).attachments.remove(hub.id, page.id, notes.id)).rejects.toMatchObject({
      status: 403,
      message: "Insufficient hub role",
    });
    await as(hubAdministrator).hubs.removeMember(hub.id, outsider.id);
    for (const user of [outsider, systemAdministrator]) {
      await expect(as(user).attachments.remove(hub.id, page.id, notes.id)).rejects.toMatchObject({
        status: 403,
        message: "Hub access required",
      });
    }
    const signedOut = as(editor);
    signedOut.state.currentUser = null;
    await expect(signedOut.attachments.remove(hub.id, page.id, notes.id)).rejects.toMatchObject({ status: 401 });
    expect(await listed()).toEqual(["minutes.txt", "notes.txt"]);

    await as(editor).attachments.remove(hub.id, page.id, notes.id);
    await as(hubAdministrator).attachments.remove(hub.id, page.id, minutes.id);

    expect(await listed()).toEqual([]);
    expect((await as(editor).pages.get(hub.id, page.id)).attachments).toEqual([]);
    await expect(as(editor).attachments.versions(hub.id, page.id, notes.id)).rejects.toMatchObject({
      status: 404,
      message: "Attachment not found",
    });
    // Gone is gone.
    await expect(as(editor).attachments.remove(hub.id, page.id, notes.id)).rejects.toMatchObject({
      status: 404,
      message: "Attachment not found",
    });
  });

  it("refuses to remove the hub's last active hub administrator, and removes a deactivated one", async () => {
    const { hub, hubAdministrator, outsider, as } = hubWithItsHubAdministrator();
    const api = as(hubAdministrator);
    const leave = () => api.hubs.removeMember(hub.id, hubAdministrator.id);

    await expect(leave()).rejects.toMatchObject({
      status: 400,
      message: "This is the hub's last active hub administrator. Name another hub administrator first.",
    });

    // A deactivated second hub administrator does not count, and can be removed.
    await api.hubs.assignMember(hub.id, { user_id: outsider.id, role: "admin" });
    outsider.is_active = false;
    await expect(leave()).rejects.toMatchObject({ status: 400 });
    await api.hubs.removeMember(hub.id, outsider.id);

    // With a second active hub administrator, the first removes themselves.
    outsider.is_active = true;
    await api.hubs.assignMember(hub.id, { user_id: outsider.id, role: "admin" });
    await leave();
    expect(await as(hubAdministrator).hubs.list()).toEqual([]);
  });
});

describe("createFakeApi: the indexing overview", () => {
  it("orders the hubs as the server's hub directory does: by name, then by id", async () => {
    const admin = fakeUser({ role: "admin" });
    const hubs = [
      fakeHub({ id: "hub-b", name: "Tea" }),
      fakeHub({ id: "hub-c", name: "Coffee" }),
      fakeHub({ id: "hub-a", name: "Tea" }),
    ];
    const api = createFakeApi({ users: [admin], currentUser: admin, hubs });

    const overview = await api.indexing.overview();

    expect(overview.hubs.map((h) => h.id)).toEqual(["hub-c", "hub-a", "hub-b"]);
    expect((await api.hubs.directory()).map((h) => h.id)).toEqual(["hub-c", "hub-a", "hub-b"]);
  });
});

describe("createFakeApi decides a lockout as the server does", () => {
  const LOCKED_OUT = {
    status: 429,
    code: "lockout",
    message:
      "Too many sign-in attempts. Please try again in 15 minutes, or get an email with a link to sign in sooner.",
  };
  const MINUTE = 60 * 1000;
  const wiki = () =>
    createFakeApi({
      users: [
        fakeUser({ email: "active@example.com" }),
        fakeUser({ email: "deactivated@example.com", is_active: false }),
      ],
    });
  const fail = async (api: ReturnType<typeof wiki>, email: string, times: number) => {
    for (let i = 0; i < times; i++) {
      await expect(api.auth.signIn({ email, password: "wrong" })).rejects.toMatchObject({ status: 401 });
    }
  };

  afterEach(() => {
    vi.useRealTimers();
  });

  it.each(["active@example.com", "deactivated@example.com", "nobody@example.com"])(
    "closes sign-in for %s after five failed sign-ins in a row, whatever the letter case and the password",
    async (address) => {
      const api = wiki();

      await fail(api, address, 4);
      await fail(api, address.toUpperCase(), 1);

      await expect(api.auth.signIn({ email: address, password: "password" })).rejects.toMatchObject(LOCKED_OUT);
      await expect(api.auth.signIn({ email: address, password: "wrong" })).rejects.toMatchObject(LOCKED_OUT);
    }
  );

  it("clears the count on a successful sign-in", async () => {
    const api = wiki();
    await fail(api, "active@example.com", 4);
    await api.auth.signIn({ email: "active@example.com", password: "password" });

    await fail(api, "active@example.com", 4);

    expect((await api.auth.signIn({ email: "active@example.com", password: "password" })).user.email).toBe("active@example.com");
  });

  it("counts a deactivated user's right password as a failed sign-in", async () => {
    const api = wiki();

    for (let i = 0; i < 5; i++) {
      await expect(api.auth.signIn({ email: "deactivated@example.com", password: "password" })).rejects.toMatchObject({ status: 403 });
    }

    await expect(api.auth.signIn({ email: "deactivated@example.com", password: "password" })).rejects.toMatchObject(LOCKED_OUT);
  });

  describe("on the change of one's own password", () => {
    const signedIn = async () => {
      const api = wiki();
      await api.auth.signIn({ email: "active@example.com", password: "password" });
      return api;
    };
    const change = (api: ReturnType<typeof wiki>, current_password: string) =>
      api.auth.changePassword({ current_password, new_password: "copper-window-harvest" });
    const failToChange = async (api: ReturnType<typeof wiki>, times: number) => {
      for (let i = 0; i < times; i++) {
        await expect(change(api, "wrong")).rejects.toMatchObject({ status: 400, code: "wrong_current_password" });
      }
    };

    it("counts a wrong current password with the failed sign-ins of the user's address", async () => {
      const api = await signedIn();

      await failToChange(api, 2);
      await fail(api, "Active@example.com", 2);
      await failToChange(api, 1);

      await expect(api.auth.signIn({ email: "active@example.com", password: "password" })).rejects.toMatchObject(LOCKED_OUT);
    });

    it("refuses the change during a lockout, even with the right current password, and keeps the session", async () => {
      const api = await signedIn();
      await fail(api, "active@example.com", 5);

      await expect(change(api, "password")).rejects.toMatchObject(LOCKED_OUT);

      expect(api.state.signInPassword).toBe("password");
      expect(api.state.currentUser?.email).toBe("active@example.com");
      expect(await api.hubs.list()).toEqual([]);
    });

    it("clears the count on a successful change", async () => {
      const api = await signedIn();
      await failToChange(api, 4);
      await change(api, "password");

      await failToChange(api, 4);

      expect((await api.auth.signIn({ email: "active@example.com", password: "copper-window-harvest" })).user.email).toBe(
        "active@example.com"
      );
    });
  });

  it("does not count failures spread over more than 15 minutes", async () => {
    vi.useFakeTimers();
    const api = wiki();

    for (let i = 0; i < 8; i++) {
      await fail(api, "active@example.com", 1);
      vi.advanceTimersByTime(4 * MINUTE);
    }

    expect((await api.auth.signIn({ email: "active@example.com", password: "password" })).user.email).toBe("active@example.com");
  });

  it("ends the lockout after 15 minutes, and attempts during it do not move its end", async () => {
    vi.useFakeTimers();
    const api = wiki();
    await fail(api, "active@example.com", 5);

    vi.advanceTimersByTime(15 * MINUTE - 1000);
    await expect(api.auth.signIn({ email: "active@example.com", password: "wrong" })).rejects.toMatchObject(LOCKED_OUT);
    vi.advanceTimersByTime(1000);

    expect((await api.auth.signIn({ email: "active@example.com", password: "password" })).user.email).toBe("active@example.com");
  });

  it("ends the lockout with its count on the use of an unlock link, once, without a session or a new password", async () => {
    const nina = fakeUser({ email: "Nina@example.com" });
    const api = createFakeApi({ users: [nina], unlockTokens: { "good-token": nina.id } });
    const NOT_VALID = { status: 410, kind: "gone", message: "This link is no longer valid." };
    await expect(api.auth.unlock("no-such-token")).rejects.toMatchObject(NOT_VALID);
    await fail(api, "nina@example.com", 5);

    await api.auth.unlock("good-token");

    expect(api.state.currentUser).toBeNull();
    await fail(api, "nina@example.com", 4);
    expect((await api.auth.signIn({ email: "nina@example.com", password: "password" })).user).toMatchObject(nina);
    await expect(api.auth.unlock("good-token")).rejects.toMatchObject(NOT_VALID);
  });

  it("refuses the unlock link of a user deactivated since, and the lockout stays", async () => {
    const nina = fakeUser({ email: "nina@example.com" });
    const api = createFakeApi({ users: [nina], unlockTokens: { "good-token": nina.id } });
    await fail(api, "nina@example.com", 5);
    nina.is_active = false;

    await expect(api.auth.unlock("good-token")).rejects.toMatchObject({ status: 410 });

    await expect(api.auth.signIn({ email: "nina@example.com", password: "password" })).rejects.toMatchObject(LOCKED_OUT);
  });

  it("ends the lockout with its count on a password reset, and not on one the password rule refuses", async () => {
    const nina = fakeUser({ email: "Nina@example.com" });
    const api = createFakeApi({ users: [nina], resetTokens: { "good-token": nina.id } });
    await fail(api, "nina@example.com", 5);

    await expect(api.auth.resetPassword({ token: "good-token", password: "short-one" })).rejects.toMatchObject({
      status: 422,
    });
    await expect(api.auth.signIn({ email: "nina@example.com", password: "password" })).rejects.toMatchObject(LOCKED_OUT);

    // The reset gives no session: the answer is empty and nobody is signed in by it.
    expect(await api.auth.resetPassword({ token: "good-token", password: "a-newly-chosen-password" })).toBeUndefined();
    expect(api.state.currentUser).toBeNull();

    expect((await api.auth.signIn({ email: "nina@example.com", password: "a-newly-chosen-password" })).user).toMatchObject(nina);
    await fail(api, "nina@example.com", 4);
    expect((await api.auth.signIn({ email: "nina@example.com", password: "a-newly-chosen-password" })).user).toMatchObject(nina);
  });
});

describe("createFakeApi decides two-step sign-in as the server does", () => {
  const CODE_NEEDED = { status: 401, code: "code_needed", message: "Enter the code from your authenticator." };
  const WRONG_CODE = { status: 401, code: "wrong_code", message: "That code is not correct." };
  const LOCKED_OUT = { status: 429, code: "lockout" };
  const wiki = () => {
    const nina = fakeUser({ email: "nina@example.com", has_authenticator: true });
    return { nina, api: createFakeApi({ users: [nina, fakeUser({ email: "omar@example.com" })] }) };
  };

  it("asks a user with an authenticator for a code after the right password, and nobody else", async () => {
    const { api, nina } = wiki();

    await expect(api.auth.signIn({ email: "nina@example.com", password: "password" })).rejects.toMatchObject(CODE_NEEDED);
    expect(api.state.currentUser).toBeNull();
    expect((await api.auth.signIn({ email: "omar@example.com", password: "password" })).user.email).toBe("omar@example.com");
    expect((await api.auth.signIn({ email: "nina@example.com", password: "password", code: api.state.authenticatorCode })).user).toMatchObject(nina);
  });

  it("says nothing about codes on a wrong password, even with the right code", async () => {
    const { api } = wiki();

    const refused = await api.auth.signIn({ email: "nina@example.com", password: "wrong", code: api.state.authenticatorCode }).catch((e) => e);

    expect(refused).toMatchObject({ status: 401, message: "Incorrect email or password" });
    expect(refused.code).toBeUndefined();
  });

  it("neither counts nor clears the count when it asks for a code", async () => {
    const { api } = wiki();
    for (let i = 0; i < 4; i++) await api.auth.signIn({ email: "nina@example.com", password: "wrong" }).catch(() => {});

    for (let i = 0; i < 3; i++) {
      await expect(api.auth.signIn({ email: "nina@example.com", password: "password" })).rejects.toMatchObject(CODE_NEEDED);
    }
    await expect(api.auth.signIn({ email: "nina@example.com", password: "wrong" })).rejects.toMatchObject({ status: 401 });

    await expect(api.auth.signIn({ email: "nina@example.com", password: "password" })).rejects.toMatchObject(LOCKED_OUT);
  });

  it("counts a wrong code as a failed sign-in: five close the address, and a right one clears the count", async () => {
    const { api } = wiki();
    for (let i = 0; i < 4; i++) {
      await expect(api.auth.signIn({ email: "nina@example.com", password: "password", code: "000000" })).rejects.toMatchObject(WRONG_CODE);
    }
    await api.auth.signIn({ email: "nina@example.com", password: "password", code: api.state.authenticatorCode });

    for (let i = 0; i < 5; i++) {
      await expect(api.auth.signIn({ email: "nina@example.com", password: "password", code: "000000" })).rejects.toMatchObject(WRONG_CODE);
    }
    await expect(
      api.auth.signIn({ email: "nina@example.com", password: "password", code: api.state.authenticatorCode })
    ).rejects.toMatchObject(LOCKED_OUT);
  });

  it("refuses a deactivated user before any code is asked", async () => {
    const api = createFakeApi({
      users: [fakeUser({ email: "gone@example.com", is_active: false, has_authenticator: true })],
    });

    await expect(api.auth.signIn({ email: "gone@example.com", password: "password" })).rejects.toMatchObject({ status: 403 });
  });

  describe("setting up an authenticator", () => {
    const signedIn = () => {
      const omar = fakeUser({ email: "omar@example.com" });
      return { omar, api: createFakeApi({ users: [omar], currentUser: omar }) };
    };

    it("needs the right password, and changes nothing for sign-in until a first code is confirmed", async () => {
      const { api, omar } = signedIn();

      await expect(api.auth.beginAuthenticatorSetUp("wrong")).rejects.toMatchObject({
        status: 400,
        code: "wrong_current_password",
      });
      const setUp = await api.auth.beginAuthenticatorSetUp("password");

      expect(setUp.otpauth_uri).toContain(`secret=${setUp.secret}`);
      expect(setUp.otpauth_uri).toContain("omar%40example.com");
      expect(omar.has_authenticator).toBe(false);
      expect((await api.auth.signIn({ email: "omar@example.com", password: "password" })).user).toMatchObject(omar);

      await expect(api.auth.completeAuthenticatorSetUp("000000")).rejects.toMatchObject({
        status: 400,
        code: "wrong_code",
      });
      expect(omar.has_authenticator).toBe(false);

      await api.auth.completeAuthenticatorSetUp(api.state.authenticatorCode);

      expect(omar.has_authenticator).toBe(true);
      await expect(api.auth.signIn({ email: "omar@example.com", password: "password" })).rejects.toMatchObject(CODE_NEEDED);
    });

    it("refuses a code before set-up began, and set-up over an authenticator", async () => {
      const { api } = signedIn();

      await expect(api.auth.completeAuthenticatorSetUp(api.state.authenticatorCode)).rejects.toMatchObject({
        status: 409,
      });
      await api.auth.beginAuthenticatorSetUp("password");
      await api.auth.completeAuthenticatorSetUp(api.state.authenticatorCode);

      await expect(api.auth.beginAuthenticatorSetUp("password")).rejects.toMatchObject({ status: 409 });
    });

    it("counts wrong passwords and wrong codes as failed sign-ins, and is refused during a lockout", async () => {
      const { api } = signedIn();
      await api.auth.beginAuthenticatorSetUp("password");
      for (let i = 0; i < 2; i++) await api.auth.beginAuthenticatorSetUp("wrong").catch(() => {});
      for (let i = 0; i < 3; i++) await api.auth.completeAuthenticatorSetUp("000000").catch(() => {});

      await expect(api.auth.beginAuthenticatorSetUp("password")).rejects.toMatchObject(LOCKED_OUT);
      await expect(api.auth.completeAuthenticatorSetUp(api.state.authenticatorCode)).rejects.toMatchObject(
        LOCKED_OUT
      );
    });
  });

  describe("recovery codes", () => {
    /** Omar, signed in, with an authenticator just set up; the ten recovery codes set-up answered with. */
    const setUp = async () => {
      const omar = fakeUser({ email: "omar@example.com" });
      const api = createFakeApi({ users: [omar], currentUser: omar });
      await api.auth.beginAuthenticatorSetUp("password");
      return { api, codes: (await api.auth.completeAuthenticatorSetUp(api.state.authenticatorCode)).recoveryCodes };
    };

    it("takes a recovery code in place of the code, once, whatever its letter case and separators, and says how many are left", async () => {
      const { api, codes } = await setUp();

      const first = await api.auth.signIn({ email: "omar@example.com", password: "password", code: codes[0] });
      const second = await api.auth.signIn({ email: "omar@example.com", password: "password", code: codes[1].toLowerCase().replaceAll("-", " ") });

      expect(first.recoveryCodesLeft).toBe(9);
      expect(second.recoveryCodesLeft).toBe(8);
      await expect(api.auth.signIn({ email: "omar@example.com", password: "password", code: codes[0] })).rejects.toMatchObject(WRONG_CODE);
      // The authenticator is as it was, and its code says nothing of recovery codes.
      const withTheAuthenticator = await api.auth.signIn({ email: "omar@example.com", password: "password", code: api.state.authenticatorCode });
      expect(withTheAuthenticator.recoveryCodesLeft).toBeUndefined();
    });

    it("counts a wrong recovery code as a failed sign-in", async () => {
      const { api, codes } = await setUp();
      for (let i = 0; i < 5; i++) {
        await expect(api.auth.signIn({ email: "omar@example.com", password: "password", code: "AAAA-AAAA-AAAA-AAAA" })).rejects.toMatchObject(
          WRONG_CODE
        );
      }

      await expect(api.auth.signIn({ email: "omar@example.com", password: "password", code: codes[0] })).rejects.toMatchObject(LOCKED_OUT);
    });

    it("gives a new set for the password and a code from the authenticator, and voids the old one", async () => {
      const { api, codes: old } = await setUp();

      const fresh = await api.auth.newRecoveryCodes({ password: "password", code: api.state.authenticatorCode });

      expect(new Set(fresh).size).toBe(10);
      expect(fresh.filter((code) => old.includes(code))).toEqual([]);
      await expect(api.auth.signIn({ email: "omar@example.com", password: "password", code: old[0] })).rejects.toMatchObject(WRONG_CODE);
      expect((await api.auth.signIn({ email: "omar@example.com", password: "password", code: fresh[0] })).recoveryCodesLeft).toBe(9);
    });

    it("refuses a new set on a wrong password or code, counting each, and to a user without an authenticator", async () => {
      const { api, codes } = await setUp();

      await expect(api.auth.newRecoveryCodes({ password: "wrong", code: api.state.authenticatorCode })).rejects.toMatchObject({
        status: 400,
        code: "wrong_current_password",
      });
      // A recovery code is not a code from the authenticator.
      for (const wrong of ["000000", codes[0], codes[0], codes[0]]) {
        await expect(api.auth.newRecoveryCodes({ password: "password", code: wrong })).rejects.toMatchObject({
          status: 400,
          code: "wrong_code",
        });
      }
      await expect(api.auth.newRecoveryCodes({ password: "password", code: api.state.authenticatorCode })).rejects.toMatchObject(
        LOCKED_OUT
      );

      const nina = fakeUser({ email: "nina@example.com" });
      const other = createFakeApi({ users: [nina], currentUser: nina });
      await expect(other.auth.newRecoveryCodes({ password: "password", code: other.state.authenticatorCode })).rejects.toMatchObject({
        status: 409,
        code: "no_authenticator",
      });
    });
  });

  describe("moving and turning off an authenticator", () => {
    /** Omar, signed in, with an authenticator just set up; the recovery codes set-up answered with. */
    const setUp = async () => {
      const omar = fakeUser({ email: "omar@example.com" });
      const api = createFakeApi({ users: [omar], currentUser: omar });
      await api.auth.beginAuthenticatorSetUp("password");
      const { recoveryCodes } = await api.auth.completeAuthenticatorSetUp(api.state.authenticatorCode);
      return { api, omar, codes: recoveryCodes };
    };

    it("moves for the password and a code, then a first code: the old recovery codes stay until then and a new set follows", async () => {
      const { api, omar, codes: old } = await setUp();

      const begun = await api.auth.beginAuthenticatorMove({ password: "password", code: api.state.authenticatorCode });

      expect(begun.secret).toBe(api.state.authenticatorSecret);
      expect(omar.has_authenticator).toBe(true);
      expect(api.state.recoveryCodes[omar.id]).toEqual(old);

      const fresh = (await api.auth.completeAuthenticatorSetUp(api.state.authenticatorCode)).recoveryCodes;

      expect(new Set(fresh).size).toBe(10);
      expect(fresh.filter((code) => old.includes(code))).toEqual([]);
      expect(omar.has_authenticator).toBe(true);
      await expect(api.auth.signIn({ email: "omar@example.com", password: "password", code: old[0] })).rejects.toMatchObject(WRONG_CODE);
      // The move is over.
      await expect(api.auth.completeAuthenticatorSetUp(api.state.authenticatorCode)).rejects.toMatchObject({
        status: 409,
      });
    });

    it("turns off for the password and a code: the password alone signs in and the recovery codes are gone", async () => {
      const { api, omar } = await setUp();

      await api.auth.turnOffAuthenticator({ password: "password", code: api.state.authenticatorCode });

      expect(omar.has_authenticator).toBe(false);
      expect(api.state.recoveryCodes[omar.id]).toBeUndefined();
      expect((await api.auth.signIn({ email: "omar@example.com", password: "password" })).user).toMatchObject(omar);
    });

    it("refuses both on a wrong password or code, counting each, and to a user without an authenticator", async () => {
      const { api, omar, codes } = await setUp();

      await expect(api.auth.beginAuthenticatorMove({ password: "wrong", code: api.state.authenticatorCode })).rejects.toMatchObject({
        status: 400,
        code: "wrong_current_password",
      });
      await expect(api.auth.turnOffAuthenticator({ password: "wrong", code: api.state.authenticatorCode })).rejects.toMatchObject({
        status: 400,
        code: "wrong_current_password",
      });
      await expect(api.auth.beginAuthenticatorMove({ password: "password", code: "000000" })).rejects.toMatchObject(
        { status: 400, code: "wrong_code" }
      );
      // A recovery code is not a code from the authenticator.
      for (const wrong of ["000000", codes[0]]) {
        await expect(api.auth.turnOffAuthenticator({ password: "password", code: wrong })).rejects.toMatchObject({
          status: 400,
          code: "wrong_code",
        });
      }
      await expect(api.auth.beginAuthenticatorMove({ password: "password", code: api.state.authenticatorCode })).rejects.toMatchObject(
        LOCKED_OUT
      );
      await expect(api.auth.turnOffAuthenticator({ password: "password", code: api.state.authenticatorCode })).rejects.toMatchObject(
        LOCKED_OUT
      );
      expect(omar.has_authenticator).toBe(true);

      const nina = fakeUser({ email: "nina@example.com" });
      const other = createFakeApi({ users: [nina], currentUser: nina });
      for (const refused of [other.auth.beginAuthenticatorMove, other.auth.turnOffAuthenticator]) {
        await expect(refused({ password: "password", code: other.state.authenticatorCode })).rejects.toMatchObject({
          status: 409,
          code: "no_authenticator",
        });
      }
    });
  });
});

describe("createFakeApi: remembered browsers", () => {
  const CODE_NEEDED = { status: 401, code: "code_needed" };

  /** Nina and Omar have authenticators; Nina has just had a browser remembered, and `token` is what it keeps. */
  const wiki = async () => {
    const nina = fakeUser({ email: "nina@example.com", has_authenticator: true });
    const omar = fakeUser({ email: "omar@example.com", has_authenticator: true });
    const ada = fakeUser({ email: "ada@example.com", role: "admin" });
    const api = createFakeApi({ users: [nina, omar, ada] });
    const code = api.state.authenticatorCode;
    const signedIn = await api.auth.signIn({ email: "nina@example.com", password: "password", code, remember_browser: true });
    return { api, nina, ada, code, token: signedIn.rememberedBrowserToken as string };
  };

  it("returns a token for a code from the authenticator with the request to remember, and otherwise none", async () => {
    const { api, code, token } = await wiki();
    expect(token).toBeTruthy();

    expect((await api.auth.signIn({ email: "nina@example.com", password: "password", code })).rememberedBrowserToken).toBeUndefined();
    // A recovery code remembers nothing, and neither does a user without an authenticator.
    api.state.recoveryCodes[api.state.users[0].id] = ["AAAA-BBBB-CCCC-DDDD"];
    const afterARecoveryCode = await api.auth.signIn({ email: "nina@example.com", password: "password", code: "AAAA-BBBB-CCCC-DDDD", remember_browser: true });
    expect(afterARecoveryCode.rememberedBrowserToken).toBeUndefined();
    api.state.users[2].has_authenticator = false;
    const withoutAnAuthenticator = await api.auth.signIn({ email: "ada@example.com", password: "password", remember_browser: true });
    expect(withoutAnAuthenticator.rememberedBrowserToken).toBeUndefined();
  });

  it("signs in without a code for the right password and the token, its own user only", async () => {
    const { api, nina, token } = await wiki();

    const signedIn = await api.auth.signIn({ email: "nina@example.com", password: "password", remembered_browser_token: token });
    expect(signedIn.user.id).toBe(nina.id);
    expect(signedIn.rememberedBrowserToken).toBeUndefined();

    await expect(api.auth.signIn({ email: "nina@example.com", password: "wrong", remembered_browser_token: token })).rejects.toMatchObject({
      status: 401,
      message: "Incorrect email or password",
    });
    await expect(api.auth.signIn({ email: "omar@example.com", password: "password", remembered_browser_token: token })).rejects.toMatchObject(CODE_NEEDED);
    await expect(
      api.auth.signIn({ email: "nina@example.com", password: "password", remembered_browser_token: "made-up" })
    ).rejects.toMatchObject(CODE_NEEDED);
  });

  const events: [string, (seeded: Awaited<ReturnType<typeof wiki>>) => Promise<string>][] = [
    ["the user asks to forget all browsers", async ({ api }) => (await api.auth.forgetRememberedBrowsers(), "password")],
    [
      "the password is changed",
      async ({ api }) => {
        await api.auth.changePassword({ current_password: "password", new_password: "a-new-long-password" });
        return "a-new-long-password";
      },
    ],
    [
      "the password is reset",
      async ({ api, nina }) => {
        api.state.resetTokens["reset-token"] = nina.id;
        await api.auth.resetPassword({ token: "reset-token", password: "a-new-long-password" });
        return "a-new-long-password";
      },
    ],
    [
      "the authenticator is moved",
      async ({ api, code }) => {
        await api.auth.beginAuthenticatorMove({ password: "password", code });
        await api.auth.completeAuthenticatorSetUp(code);
        return "password";
      },
    ],
    [
      "the authenticator is turned off, and set up again",
      async ({ api, code }) => {
        await api.auth.turnOffAuthenticator({ password: "password", code });
        await api.auth.beginAuthenticatorSetUp("password");
        await api.auth.completeAuthenticatorSetUp(code);
        return "password";
      },
    ],
    [
      "the user is deactivated, and activated again",
      async ({ api, nina, ada }) => {
        api.state.currentUser = ada;
        await api.users.update(nina.id, { is_active: false });
        await api.users.update(nina.id, { is_active: true });
        return "password";
      },
    ],
  ];

  it.each(events)("asks for a code again once %s", async (_, event) => {
    const seeded = await wiki();
    await seeded.api.auth.signIn({ email: "nina@example.com", password: "password", remembered_browser_token: seeded.token });

    const password = await event(seeded);

    await expect(
      seeded.api.auth.signIn({ email: "nina@example.com", password, remembered_browser_token: seeded.token })
    ).rejects.toMatchObject(CODE_NEEDED);
  });

  it("forgets nobody else's browsers, and needs a session", async () => {
    const { api, code, token } = await wiki();
    await api.auth.signIn({ email: "omar@example.com", password: "password", code });
    await api.auth.forgetRememberedBrowsers();

    expect((await api.auth.signIn({ email: "nina@example.com", password: "password", remembered_browser_token: token })).user.email).toBe(
      "nina@example.com"
    );

    api.state.currentUser = null;
    await expect(api.auth.forgetRememberedBrowsers()).rejects.toMatchObject({ status: 401 });
  });
});

describe("createFakeApi decides the two-step sign-in requirement as the server does", () => {
  const SET_UP_DUE = { status: 403, code: "set_up_due" };
  /** Root, a system administrator with an authenticator and signed in, and Nina, a user without one. */
  const wiki = (requirement: "required" | "optional" = "optional") => {
    const root = fakeUser({ email: "root@example.com", role: "admin", has_authenticator: true });
    const nina = fakeUser({ email: "nina@example.com" });
    return { root, nina, api: createFakeApi({ users: [root, nina], currentUser: root, requirement }) };
  };

  it("is optional until changed, and only a system administrator reads and changes it", async () => {
    const { api, nina } = wiki();

    expect(await api.twoStepSignIn.settings()).toMatchObject({ requirement: "optional" });
    expect(await api.twoStepSignIn.changeSettings({ requirement: "required" })).toMatchObject({ requirement: "required" });
    expect(await api.twoStepSignIn.settings()).toMatchObject({ requirement: "required" });

    api.state.currentUser = nina;
    await expect(api.twoStepSignIn.settings()).rejects.toMatchObject({ status: 403 });
    await expect(api.twoStepSignIn.changeSettings({ requirement: "optional" })).rejects.toMatchObject({ status: 403 });
    expect(api.state.requirement).toBe("required");
  });

  it("refuses required from a system administrator without an authenticator, and optional from nobody", async () => {
    const { api, root } = wiki();
    root.has_authenticator = false;

    await expect(api.twoStepSignIn.changeSettings({ requirement: "required" })).rejects.toMatchObject({
      status: 409,
      code: "no_authenticator",
      message: "Set up your own authenticator before requiring two-step sign-in of everyone.",
    });
    expect(api.state.requirement).toBe("optional");

    api.state.requirement = "required";
    expect(await api.twoStepSignIn.changeSettings({ requirement: "optional" })).toMatchObject({ requirement: "optional" });
  });

  it("keeps the period of remembered browsers at 7 days until a system administrator sets 1 to 30 whole days", async () => {
    const { api, nina } = wiki();

    expect(await api.twoStepSignIn.settings()).toEqual({ requirement: "optional", remembered_browser_days: 7 });
    expect(await api.twoStepSignIn.changeSettings({ remembered_browser_days: 3 })).toEqual({
      requirement: "optional",
      remembered_browser_days: 3,
    });
    // What a change leaves out stays as it is.
    expect(await api.twoStepSignIn.changeSettings({ requirement: "required" })).toEqual({
      requirement: "required",
      remembered_browser_days: 3,
    });

    for (const days of [0, 31, 1.5]) {
      await expect(api.twoStepSignIn.changeSettings({ remembered_browser_days: days })).rejects.toMatchObject({
        status: 422,
      });
    }
    api.state.currentUser = nina;
    await expect(api.twoStepSignIn.changeSettings({ remembered_browser_days: 5 })).rejects.toMatchObject({ status: 403 });
    expect(api.state.rememberedBrowserDays).toBe(3);
  });

  it("says the period when it asks for a code, and with remembering off accepts no token and returns none", async () => {
    const { api, root } = wiki();
    const code = api.state.authenticatorCode;
    const token = (await api.auth.signIn({ email: "root@example.com", password: "password", code, remember_browser: true }))
      .rememberedBrowserToken as string;
    await api.twoStepSignIn.changeSettings({ remembered_browser_days: 3 });
    await expect(api.auth.signIn({ email: "root@example.com", password: "password" })).rejects.toMatchObject({
      code: "code_needed",
      rememberedBrowserDays: 3,
    });

    api.state.currentUser = root;
    expect(await api.twoStepSignIn.changeSettings({ remembered_browser_days: null })).toMatchObject({
      remembered_browser_days: null,
    });

    await expect(api.auth.signIn({ email: "root@example.com", password: "password", remembered_browser_token: token })).rejects.toMatchObject({
      code: "code_needed",
      rememberedBrowserDays: null,
    });
    const signedIn = await api.auth.signIn({ email: "root@example.com", password: "password", code, remember_browser: true, remembered_browser_token: token });
    expect(signedIn.rememberedBrowserToken).toBeUndefined();
  });

  it("gives a user without an authenticator a set-up session: who am I says so, and nothing else answers", async () => {
    const { api } = wiki("required");

    const { user } = await api.auth.signIn({ email: "nina@example.com", password: "password" });

    expect(user).toMatchObject({ set_up_due: true, two_step_sign_in_required: true });
    expect(await api.auth.me()).toMatchObject({ email: "nina@example.com", set_up_due: true });
    await expect(api.hubs.list()).rejects.toMatchObject(SET_UP_DUE);
    await expect(api.auth.changePassword({ current_password: "password", new_password: "x" })).rejects.toMatchObject(
      SET_UP_DUE
    );
  });

  it("sets up in a set-up session without the password, and completing gives an ordinary session and the codes", async () => {
    const { api, nina } = wiki("required");
    await api.auth.signIn({ email: "nina@example.com", password: "password" });

    await api.auth.beginAuthenticatorSetUp();
    await expect(api.auth.completeAuthenticatorSetUp("000000")).rejects.toMatchObject({ status: 400, code: "wrong_code" });
    const completed = await api.auth.completeAuthenticatorSetUp(api.state.authenticatorCode);

    expect(completed).toEqual({ recoveryCodes: completed.recoveryCodes });
    expect(new Set(completed.recoveryCodes).size).toBe(10);
    expect(nina.has_authenticator).toBe(true);
    // The browser's session is the ordinary one now.
    expect(await api.auth.me()).toMatchObject({ has_authenticator: true, set_up_due: false });
    expect(await api.hubs.list()).toEqual([]);
  });

  it("still asks an ordinary session for the password to begin set-up", async () => {
    const { api, nina } = wiki();
    api.state.currentUser = nina;

    await expect(api.auth.beginAuthenticatorSetUp()).rejects.toMatchObject({ code: "wrong_current_password" });
  });

  it("leaves a session opened before the change as it was, and signs in a user with an authenticator as before", async () => {
    const { api, nina } = wiki();
    await api.auth.signIn({ email: "nina@example.com", password: "password" });
    api.state.requirement = "required";

    expect(await api.auth.me()).toMatchObject({ set_up_due: false, two_step_sign_in_required: true });
    expect(await api.hubs.list()).toEqual([]);

    nina.has_authenticator = true;
    await expect(api.auth.signIn({ email: "nina@example.com", password: "password" })).rejects.toMatchObject({ code: "code_needed" });
    const withCode = await api.auth.signIn({ email: "nina@example.com", password: "password", code: api.state.authenticatorCode });
    expect(withCode.user.set_up_due).toBe(false);
    // Setting optional changes nobody's authenticator.
    api.state.requirement = "optional";
    await expect(api.auth.signIn({ email: "nina@example.com", password: "password" })).rejects.toMatchObject({ code: "code_needed" });
  });

  it("answers an accepted invitation with a set-up session while required, and an ordinary one while optional", async () => {
    const invitations = [fakeInvitation({ email: "new@example.com" }), fakeInvitation({ email: "next@example.com" })];
    const api = createFakeApi({
      invitations,
      invitationTokens: { first: invitations[0].id, second: invitations[1].id },
      requirement: "required",
    });
    const accept = (token: string) => api.invitations.accept({ token, full_name: "Someone New", password: "a-long-enough-password" });

    expect((await accept("first")).user.set_up_due).toBe(true);
    await expect(api.hubs.list()).rejects.toMatchObject(SET_UP_DUE);

    api.state.requirement = "optional";
    expect((await accept("second")).user.set_up_due).toBe(false);
    expect(await api.hubs.list()).toEqual([]);
  });

  it("refuses turning off while required, counting nothing, and allows it again once optional; moving works in both", async () => {
    const { api, root } = wiki("required");
    const code = api.state.authenticatorCode;

    await expect(api.auth.turnOffAuthenticator({ password: "password", code })).rejects.toMatchObject({
      status: 409,
      code: "two_step_sign_in_required",
      message: "Two-step sign-in is required of everyone, so an authenticator cannot be turned off.",
    });
    expect(root.has_authenticator).toBe(true);
    expect(api.state.failedSignIns).toEqual({});
    await api.auth.beginAuthenticatorMove({ password: "password", code });
    expect((await api.auth.completeAuthenticatorSetUp(code)).recoveryCodes).toHaveLength(10);

    api.state.requirement = "optional";
    await api.auth.beginAuthenticatorMove({ password: "password", code });
    await api.auth.turnOffAuthenticator({ password: "password", code });
    expect(root.has_authenticator).toBe(false);
  });
});

describe("createFakeApi resets an authenticator as the server does", () => {
  /** Root, a system administrator and signed in, and Nina, a user; both have authenticators. */
  const wiki = (requirement: "required" | "optional" = "optional") => {
    const root = fakeUser({ email: "root@example.com", role: "admin", has_authenticator: true });
    const nina = fakeUser({ email: "nina@example.com", has_authenticator: true });
    return { root, nina, api: createFakeApi({ users: [root, nina], currentUser: root, requirement }) };
  };

  it("removes the authenticator, the recovery codes and the remembered browsers, and the password alone signs in", async () => {
    const { api, root, nina } = wiki();
    api.state.recoveryCodes[nina.id] = ["AAAA-BBBB-CCCC-DDDD"];
    api.state.rememberedBrowsers[nina.id] = ["a-token"];

    await api.users.resetAuthenticator(nina.id);

    expect(nina.has_authenticator).toBe(false);
    expect(api.state.recoveryCodes[nina.id]).toBeUndefined();
    expect(api.state.rememberedBrowsers[nina.id]).toBeUndefined();
    expect(root.has_authenticator).toBe(true);
    expect((await api.auth.signIn({ email: "nina@example.com", password: "password" })).user.set_up_due).toBe(false);
  });

  it("drops a move the user had begun: a first code confirms nothing afterwards", async () => {
    const { api, root, nina } = wiki();
    api.state.currentUser = nina;
    await api.auth.beginAuthenticatorMove({ password: "password", code: api.state.authenticatorCode });
    api.state.currentUser = root;

    await api.users.resetAuthenticator(nina.id);

    api.state.currentUser = nina;
    await expect(api.auth.completeAuthenticatorSetUp(api.state.authenticatorCode)).rejects.toMatchObject({
      status: 409,
      code: "set_up_refused",
    });
    expect(nina.has_authenticator).toBe(false);
  });

  it("while required, the user reset gets a set-up session at the next sign-in", async () => {
    const { api, nina } = wiki("required");

    await api.users.resetAuthenticator(nina.id);

    expect((await api.auth.signIn({ email: "nina@example.com", password: "password" })).user.set_up_due).toBe(true);
  });

  it("refuses one's own, a user without an authenticator, and anyone who is not a system administrator", async () => {
    const { api, root, nina } = wiki();

    await expect(api.users.resetAuthenticator(root.id)).rejects.toMatchObject({
      status: 400,
      message: "System administrators cannot reset their own authenticator",
    });
    expect(root.has_authenticator).toBe(true);

    api.state.currentUser = nina;
    await expect(api.users.resetAuthenticator(root.id)).rejects.toMatchObject({ status: 403 });
    expect(root.has_authenticator).toBe(true);

    api.state.currentUser = root;
    nina.has_authenticator = false;
    await expect(api.users.resetAuthenticator(nina.id)).rejects.toMatchObject({
      status: 409,
      code: "no_authenticator",
      message: "This user has no authenticator set up.",
    });
  });
});
