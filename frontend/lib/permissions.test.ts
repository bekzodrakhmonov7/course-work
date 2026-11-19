import { describe, expect, it } from "vitest";
import type { GlobalRole, HubRole, MyHubRole } from "@/lib/api";
import { fakeUser } from "@/lib/api/fake";
import {
  canChangeGlobalRoleAndActiveState,
  canCreateHub,
  canDisposeOfPage,
  canEditPages,
  canManageHub,
  canRestoreDeletedPages,
  canSeeAdminArea,
  canSeeDeletedPages,
  canSeeIndexStatus,
} from "./permissions";

describe("questions about a user", () => {
  it.each<[GlobalRole, boolean]>([
    ["user", false],
    ["admin", true],
  ])("canCreateHub: global %s → %s", (role, expected) => {
    expect(canCreateHub(fakeUser({ role }))).toBe(expected);
  });

  it.each<[GlobalRole, boolean]>([
    ["user", false],
    ["admin", true],
  ])("canSeeAdminArea: global %s → %s", (role, expected) => {
    expect(canSeeAdminArea(fakeUser({ role }))).toBe(expected);
  });

  it("nobody signed in may do nothing", () => {
    for (const user of [null, undefined]) {
      expect(canCreateHub(user)).toBe(false);
      expect(canSeeAdminArea(user)).toBe(false);
    }
  });
});

describe("canChangeGlobalRoleAndActiveState: may this actor change that user's global role and active state", () => {
  const me = fakeUser({ role: "admin" });

  it.each<GlobalRole>(["user", "admin"])("a system administrator may, for another user with global %s", (role) => {
    expect(canChangeGlobalRoleAndActiveState(me, fakeUser({ role }))).toBe(true);
  });

  it("a system administrator may not for themselves", () => {
    expect(canChangeGlobalRoleAndActiveState(me, me)).toBe(false);
    // The same person as the API returned them a second time, not the same object.
    expect(canChangeGlobalRoleAndActiveState(me, { ...me })).toBe(false);
  });

  it.each<GlobalRole>(["user", "admin"])("a `user` may not, for a target with global %s", (role) => {
    const actor = fakeUser({ role: "user" });
    expect(canChangeGlobalRoleAndActiveState(actor, fakeUser({ role }))).toBe(false);
    expect(canChangeGlobalRoleAndActiveState(actor, actor)).toBe(false);
  });

  it("nobody signed in may not", () => {
    for (const actor of [null, undefined]) {
      expect(canChangeGlobalRoleAndActiveState(actor, fakeUser({ role: "user" }))).toBe(false);
      expect(canChangeGlobalRoleAndActiveState(actor, fakeUser({ role: "admin" }))).toBe(false);
    }
  });
});

describe("questions about the signed-in user inside a hub", () => {
  // The hub role alone decides: these questions are not even told the global role (docs/adr/0008).
  // A non-member has no hub role to ask about; the server refuses them and the hub gate shows that.
  it.each<[HubRole, boolean, boolean]>([
    ["viewer", false, false],
    ["editor", true, false],
    ["admin", true, true],
  ])("hub role %s: canEditPages → %s, canManageHub → %s", (role, mayEditPages, mayManageHub) => {
    const myRole: MyHubRole = { role };
    expect(canEditPages(myRole, { archived_at: null })).toBe(mayEditPages);
    expect(canManageHub(myRole)).toBe(mayManageHub);
  });

  const me = fakeUser();
  it.each<[HubRole, string | null, boolean]>([
    ["editor", me.id, true],
    ["editor", "someone-else", false],
    ["editor", null, false],
    ["admin", "someone-else", true],
    ["admin", null, true],
    ["viewer", me.id, false],
  ])("hub role %s, page created by %s: canDisposeOfPage → %s", (role, createdBy, expected) => {
    expect(canDisposeOfPage(me, { role }, { archived_at: null }, { created_by_id: createdBy })).toBe(expected);
  });

  it("nobody moves or deletes a page in an archived hub, nor when signed out", () => {
    const archived = { archived_at: "2026-11-17T09:30:00Z" };
    expect(canDisposeOfPage(me, { role: "admin" }, archived, { created_by_id: me.id })).toBe(false);
    expect(canDisposeOfPage(null, { role: "admin" }, { archived_at: null }, { created_by_id: null })).toBe(false);
  });

  it.each<[HubRole, boolean]>([
    ["viewer", false],
    ["editor", false],
    ["admin", true],
  ])("hub role %s in an archived hub: nobody edits pages, canManageHub → %s", (role, mayManageHub) => {
    const myRole: MyHubRole = { role };
    expect(canEditPages(myRole, { archived_at: "2026-11-17T09:30:00Z" })).toBe(false);
    expect(canManageHub(myRole)).toBe(mayManageHub);
  });

  it.each<[HubRole, boolean]>([
    ["viewer", false],
    ["editor", true],
    ["admin", true],
  ])("hub role %s: canSeeIndexStatus → %s, archived hub or not", (role, maySee) => {
    expect(canSeeIndexStatus({ role })).toBe(maySee);
  });

  it.each<[HubRole, boolean]>([
    ["viewer", false],
    ["editor", true],
    ["admin", true],
  ])("hub role %s: canSeeDeletedPages and canRestoreDeletedPages → %s, but nobody restores in an archived hub", (role, may) => {
    const myRole: MyHubRole = { role };
    expect(canSeeDeletedPages(myRole)).toBe(may);
    expect(canRestoreDeletedPages(myRole, { archived_at: null })).toBe(may);
    expect(canRestoreDeletedPages(myRole, { archived_at: "2026-11-17T09:30:00Z" })).toBe(false);
  });
});
