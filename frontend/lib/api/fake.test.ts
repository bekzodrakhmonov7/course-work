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
    expect(await api.hubs.list()).toHaveLength(1);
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
    const session = await api.chat.createSession({ title: null, hub_id: null });

    const events = [];
    for await (const e of api.chat.sendMessage(session.id, { content: "answer?" })) events.push(e);

    expect(events.map((e) => e.type)).toEqual(["token", "done"]);
    expect((await api.chat.getSession(session.id)).messages).toHaveLength(1);
  });

  it("derives my hub role from memberships and the global role", async () => {
    const admin = fakeUser({ role: "admin" });
    const hub = fakeHub();
    const api = createFakeApi({ users: [admin], hubs: [hub], currentUser: admin });

    expect(await api.hubs.myRole(hub.id)).toEqual({ role: null, global_role: "admin" });
    await api.hubs.assignMember(hub.id, { user_id: admin.id, role: "editor" });
    expect(await api.hubs.myRole(hub.id)).toEqual({ role: "editor", global_role: "admin" });
    expect(fakePage().attachments).toEqual([]);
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
