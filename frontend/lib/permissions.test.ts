import { describe, expect, it } from "vitest";
import type { GlobalRole, HubRole, MyHubRole } from "@/lib/api";
import { fakeUser } from "@/lib/api/fake";
import {
  assignableGlobalRoles,
  canChangeGlobalRole,
  canCreateHub,
  canEditPages,
  canManageHub,
  canManageUsers,
  isProtectedAccount,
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

  it.each<[GlobalRole, boolean]>([
    ["user", false],
    ["admin", false],
    ["superadmin", true],
  ])("canChangeGlobalRole: global %s → %s", (role, expected) => {
    expect(canChangeGlobalRole(fakeUser({ role }))).toBe(expected);
  });

  it.each<[GlobalRole, boolean]>([
    ["user", false],
    ["admin", false],
    ["superadmin", true],
  ])("isProtectedAccount: target with global %s → %s", (role, expected) => {
    expect(isProtectedAccount(fakeUser({ role }))).toBe(expected);
  });

  it("nobody signed in may do nothing", () => {
    for (const user of [null, undefined]) {
      expect(canCreateHub(user)).toBe(false);
      expect(canManageUsers(user)).toBe(false);
      expect(canChangeGlobalRole(user)).toBe(false);
    }
  });
});

describe("assignableGlobalRoles: which global roles an actor may give a target", () => {
  const allowed = (role: GlobalRole) => ({ role, allowed: true });
  const denied = (role: GlobalRole, reason: "superadmin_only" | "protected") => ({ role, allowed: false, reason });

  it("always lists the three global roles in rank order", () => {
    expect(assignableGlobalRoles(fakeUser({ role: "superadmin" })).map((r) => r.role)).toEqual(GLOBAL_ROLES);
  });

  it.each<GlobalRole>(["user", "admin"])("a global %s may only assign `user`; elevated roles are superadmin-only", (role) => {
    expect(assignableGlobalRoles(fakeUser({ role }))).toEqual([
      allowed("user"),
      denied("admin", "superadmin_only"),
      denied("superadmin", "superadmin_only"),
    ]);
  });

  it("a superadmin creating a new user may assign any global role", () => {
    expect(assignableGlobalRoles(fakeUser({ role: "superadmin" }))).toEqual([
      allowed("user"),
      allowed("admin"),
      allowed("superadmin"),
    ]);
  });

  it.each<GlobalRole>(["user", "admin"])("a superadmin editing a global %s may assign any global role", (role) => {
    expect(assignableGlobalRoles(fakeUser({ role: "superadmin" }), fakeUser({ role }))).toEqual([
      allowed("user"),
      allowed("admin"),
      allowed("superadmin"),
    ]);
  });

  it("a superadmin editing a protected account may not hand out `superadmin`", () => {
    expect(assignableGlobalRoles(fakeUser({ role: "superadmin" }), fakeUser({ role: "superadmin" }))).toEqual([
      allowed("user"),
      allowed("admin"),
      denied("superadmin", "protected"),
    ]);
  });

  it("for a non-superadmin actor, `superadmin_only` wins over `protected`", () => {
    const rows = assignableGlobalRoles(fakeUser({ role: "admin" }), fakeUser({ role: "superadmin" }));
    expect(rows[2]).toEqual(denied("superadmin", "superadmin_only"));
  });

  it("nobody signed in may assign only `user`", () => {
    for (const actor of [null, undefined]) {
      expect(assignableGlobalRoles(actor).filter((r) => r.allowed).map((r) => r.role)).toEqual(["user"]);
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

  it("a global admin acts as hub admin in a hub they are not a member of", () => {
    const globalAdmin: MyHubRole = { role: null, global_role: "admin" };
    expect(canEditPages(globalAdmin)).toBe(true);
    expect(canManageHub(globalAdmin)).toBe(true);
  });

  it("a superadmin acts as hub admin even when only a viewer there", () => {
    const superadminViewer: MyHubRole = { role: "viewer", global_role: "superadmin" };
    expect(canEditPages(superadminViewer)).toBe(true);
    expect(canManageHub(superadminViewer)).toBe(true);
  });
});
