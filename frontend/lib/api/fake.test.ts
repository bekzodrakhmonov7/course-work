import { describe, expect, it } from "vitest";
import { createFakeApi, fakeHub, fakePage, fakeUser } from "./fake";

describe("createFakeApi", () => {
  it("behaves like the real client for the common page flow", async () => {
    const user = fakeUser({ email: "a@b.c" });
    const hub = fakeHub({ name: "Docs" });
    const api = createFakeApi({ users: [user], hubs: [hub], currentUser: user });

    const page = await api.pages.create(hub.id, { title: "Intro", content: "<p>hi</p>" });
    expect(await api.pages.list(hub.id)).toEqual([page]);

    await api.pages.update(hub.id, page.id, { title: "Intro 2" });
    expect((await api.pages.get(hub.id, page.id)).title).toBe("Intro 2");

    await api.pages.remove(hub.id, page.id);
    await expect(api.pages.get(hub.id, page.id)).rejects.toMatchObject({ kind: "not_found" });
  });

  it("rejects everything but auth when signed out, and signs in with the seeded password", async () => {
    const user = fakeUser({ email: "a@b.c" });
    const api = createFakeApi({ users: [user], hubs: [fakeHub()] });

    await expect(api.hubs.list()).rejects.toMatchObject({ kind: "unauthorized" });
    await expect(api.auth.signIn("a@b.c", "wrong")).rejects.toMatchObject({ kind: "unauthorized" });

    const result = await api.auth.signIn("a@b.c", "password");
    expect(result.user).toBe(user);
    expect(await api.auth.me(result.token)).toBe(user);
    expect(await api.hubs.list()).toEqual([]);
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

    await expect(api.auth.signIn("zed@b.c", "password")).rejects.toMatchObject({ kind: "unauthorized" });
    expect((await api.auth.signIn("zed@b.c", "copper-window-harvest")).user).toBe(user);
  });

  it("streams the scripted chat reply", async () => {
    const user = fakeUser();
    const api = createFakeApi({
      users: [user],
      currentUser: user,
      chatReplies: [{ type: "token", content: "42" }, { type: "done" }],
    });
    const session = await api.chat.createSession({ title: null, hub_id: "hub-1" });

    const events = [];
    for await (const e of api.chat.sendMessage(session.id, { content: "answer?" })) events.push(e);

    expect(events.map((e) => e.type)).toEqual(["token", "done"]);
    expect((await api.chat.getSession(session.id)).messages).toHaveLength(1);
  });

  it("builds a page without attachments", () => {
    expect(fakePage().attachments).toEqual([]);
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
    api.state.members.push({ hub_id: hub.id, user_id: hubAdministrator.id, role: "admin", created_at: "", updated_at: "" });
    const as = (user: typeof outsider) => {
      api.state.currentUser = user;
      return api;
    };
    return { hub, hubAdministrator, systemAdministrator, outsider, as };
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
});
