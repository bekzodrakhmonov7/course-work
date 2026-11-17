import { describe, expect, it } from "vitest";
import type { GlobalRole, HubRole, MyHubRole } from "@/lib/api";
import { fakeUser } from "@/lib/api/fake";
import {
  canChangeGlobalRoleAndActiveState,
  canCreateHub,
  canEditPages,
  canManageHub,
  canManageUsers,
} from "./permissions";

const GLOBAL_ROLES: GlobalRole[] = ["user", "admin", "superadmin"];
// `null` is a non-member: someone with no hub role in this hub.
const HUB_ROLES: Array<HubRole | null> = [null, "viewer", "editor", "admin"];

/** Every (global role, hub role) pair, so each hub question is checked on all twelve. */
const ALL_HUB_COMBINATIONS: MyHubRole[] = GLOBAL_ROLES.flatMap((global_role) =>
  HUB_ROLES.map((role) => ({ role, global_role }))
);

const label = (r: MyHubRole) => `global ${r.global_role}, hub ${r.role ?? "none"}`;

describe("questions about a user", () => {
  it.each<[GlobalRole, boolean]>([
    ["user", false],
    ["admin", true],
    ["superadmin", true],
  ])("canCreateHub: global %s → %s", (role, expected) => {
    expect(canCreateHub(fakeUser({ role }))).toBe(expected);
  });

  it.each<[GlobalRole, boolean]>([
    ["user", false],
    ["admin", true],
    ["superadmin", true],
  ])("canManageUsers: global %s → %s", (role, expected) => {
    expect(canManageUsers(fakeUser({ role }))).toBe(expected);
  });

  it("nobody signed in may do nothing", () => {
    for (const user of [null, undefined]) {
      expect(canCreateHub(user)).toBe(false);
      expect(canManageUsers(user)).toBe(false);
    }
  });
});

describe("canChangeGlobalRoleAndActiveState: may this actor change that user's global role and active state", () => {
  const me = fakeUser({ role: "admin" });

  it.each<GlobalRole>(["user", "admin", "superadmin"])(
    "a system administrator may, for another user with global %s",
    (role) => {
      expect(canChangeGlobalRoleAndActiveState(me, fakeUser({ role }))).toBe(true);
    }
  );

  it("a system administrator may not for themselves", () => {
    expect(canChangeGlobalRoleAndActiveState(me, me)).toBe(false);
    // The same person as the API returned them a second time, not the same object.
    expect(canChangeGlobalRoleAndActiveState(me, { ...me })).toBe(false);
  });

  it("a superadmin counts as a system administrator, with no extra power and no protection", () => {
    const superadmin = fakeUser({ role: "superadmin" });
    expect(canChangeGlobalRoleAndActiveState(superadmin, me)).toBe(true);
    expect(canChangeGlobalRoleAndActiveState(superadmin, superadmin)).toBe(false);
    expect(canChangeGlobalRoleAndActiveState(me, superadmin)).toBe(true);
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
  const expectedCanEditPages = (r: MyHubRole) =>
    r.global_role !== "user" || r.role === "editor" || r.role === "admin";
  const expectedCanManageHub = (r: MyHubRole) => r.global_role !== "user" || r.role === "admin";

  it.each(ALL_HUB_COMBINATIONS.map((r) => [label(r), r] as const))("canEditPages: %s", (_, r) => {
    expect(canEditPages(r)).toBe(expectedCanEditPages(r));
  });

  it.each(ALL_HUB_COMBINATIONS.map((r) => [label(r), r] as const))("canManageHub: %s", (_, r) => {
    expect(canManageHub(r)).toBe(expectedCanManageHub(r));
  });

  // The cases the rules above are written for, spelled out so a reader sees them.
  it("a viewer may neither edit pages nor manage the hub", () => {
    const viewer: MyHubRole = { role: "viewer", global_role: "user" };
    expect(canEditPages(viewer)).toBe(false);
    expect(canManageHub(viewer)).toBe(false);
  });

  it("an editor may edit pages but not manage the hub", () => {
    const editor: MyHubRole = { role: "editor", global_role: "user" };
    expect(canEditPages(editor)).toBe(true);
    expect(canManageHub(editor)).toBe(false);
  });

  it("a hub admin may edit pages and manage the hub", () => {
    const hubAdmin: MyHubRole = { role: "admin", global_role: "user" };
    expect(canEditPages(hubAdmin)).toBe(true);
    expect(canManageHub(hubAdmin)).toBe(true);
  });

  it("a non-member with global role user may do nothing in the hub", () => {
    const nonMember: MyHubRole = { role: null, global_role: "user" };
    expect(canEditPages(nonMember)).toBe(false);
    expect(canManageHub(nonMember)).toBe(false);
  });

  it("a system administrator acts as hub administrator in a hub they are not a member of", () => {
    const systemAdministrator: MyHubRole = { role: null, global_role: "admin" };
    expect(canEditPages(systemAdministrator)).toBe(true);
    expect(canManageHub(systemAdministrator)).toBe(true);
  });

  it("a superadmin acts as hub admin even when only a viewer there", () => {
    const superadminViewer: MyHubRole = { role: "viewer", global_role: "superadmin" };
    expect(canEditPages(superadminViewer)).toBe(true);
    expect(canManageHub(superadminViewer)).toBe(true);
  });
});
