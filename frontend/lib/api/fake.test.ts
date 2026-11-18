import { afterEach, describe, expect, it, vi } from "vitest";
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
    const file = new File(["png bytes"], "pic.png", { type: "image/png" });
    const image = await as(hubAdministrator).attachments.upload(hub.id, page.id, file);
    await as(hubAdministrator).hubs.assignMember(hub.id, { user_id: outsider.id, role: "viewer" });

    // An image comes as a blob of its own type, fetched with the session like any other attachment.
    expect((await as(outsider).attachments.download(hub.id, page.id, image.id)).type).toBe("image/png");
    await expect(as(systemAdministrator).attachments.download(hub.id, page.id, image.id)).rejects.toMatchObject(FORBIDDEN);

    await as(hubAdministrator).hubs.removeMember(hub.id, outsider.id);

    await expect(as(outsider).attachments.download(hub.id, page.id, image.id)).rejects.toMatchObject(FORBIDDEN);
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
      await expect(api.auth.signIn(email, "wrong")).rejects.toMatchObject({ status: 401 });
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

      await expect(api.auth.signIn(address, "password")).rejects.toMatchObject(LOCKED_OUT);
      await expect(api.auth.signIn(address, "wrong")).rejects.toMatchObject(LOCKED_OUT);
    }
  );

  it("clears the count on a successful sign-in", async () => {
    const api = wiki();
    await fail(api, "active@example.com", 4);
    await api.auth.signIn("active@example.com", "password");

    await fail(api, "active@example.com", 4);

    expect((await api.auth.signIn("active@example.com", "password")).user.email).toBe("active@example.com");
  });

  it("counts a deactivated user's right password as a failed sign-in", async () => {
    const api = wiki();

    for (let i = 0; i < 5; i++) {
      await expect(api.auth.signIn("deactivated@example.com", "password")).rejects.toMatchObject({ status: 403 });
    }

    await expect(api.auth.signIn("deactivated@example.com", "password")).rejects.toMatchObject(LOCKED_OUT);
  });

  describe("on the change of one's own password", () => {
    const signedIn = async () => {
      const api = wiki();
      await api.auth.signIn("active@example.com", "password");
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

      await expect(api.auth.signIn("active@example.com", "password")).rejects.toMatchObject(LOCKED_OUT);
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

      expect((await api.auth.signIn("active@example.com", "copper-window-harvest")).user.email).toBe(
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

    expect((await api.auth.signIn("active@example.com", "password")).user.email).toBe("active@example.com");
  });

  it("ends the lockout after 15 minutes, and attempts during it do not move its end", async () => {
    vi.useFakeTimers();
    const api = wiki();
    await fail(api, "active@example.com", 5);

    vi.advanceTimersByTime(15 * MINUTE - 1000);
    await expect(api.auth.signIn("active@example.com", "wrong")).rejects.toMatchObject(LOCKED_OUT);
    vi.advanceTimersByTime(1000);

    expect((await api.auth.signIn("active@example.com", "password")).user.email).toBe("active@example.com");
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
    expect((await api.auth.signIn("nina@example.com", "password")).user).toEqual(nina);
    await expect(api.auth.unlock("good-token")).rejects.toMatchObject(NOT_VALID);
  });

  it("refuses the unlock link of a user deactivated since, and the lockout stays", async () => {
    const nina = fakeUser({ email: "nina@example.com" });
    const api = createFakeApi({ users: [nina], unlockTokens: { "good-token": nina.id } });
    await fail(api, "nina@example.com", 5);
    nina.is_active = false;

    await expect(api.auth.unlock("good-token")).rejects.toMatchObject({ status: 410 });

    await expect(api.auth.signIn("nina@example.com", "password")).rejects.toMatchObject(LOCKED_OUT);
  });

  it("ends the lockout with its count on a password reset, and not on one the password rule refuses", async () => {
    const nina = fakeUser({ email: "Nina@example.com" });
    const api = createFakeApi({ users: [nina], resetTokens: { "good-token": nina.id } });
    await fail(api, "nina@example.com", 5);

    await expect(api.auth.resetPassword({ token: "good-token", password: "short-one" })).rejects.toMatchObject({
      status: 422,
    });
    await expect(api.auth.signIn("nina@example.com", "password")).rejects.toMatchObject(LOCKED_OUT);

    await api.auth.resetPassword({ token: "good-token", password: "a-newly-chosen-password" });

    expect((await api.auth.signIn("nina@example.com", "a-newly-chosen-password")).user).toEqual(nina);
    await fail(api, "nina@example.com", 4);
    expect((await api.auth.signIn("nina@example.com", "a-newly-chosen-password")).user).toEqual(nina);
  });
});
