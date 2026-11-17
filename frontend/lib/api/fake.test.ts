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
