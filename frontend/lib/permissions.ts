// Every "may this person do X?" question the UI asks, in one place.
// Pure functions over the API's role shapes; no React, no fetching.
//
// Vocabulary (GLOSSARY.md): a User has one Global role (`user`, `admin`,
// `superadmin`). A Member has a Hub role in one hub (`viewer`, `editor`,
// `admin`, spoken as "hub admin"). Global admins and superadmins act as hub
// admin everywhere without being members. Bare "admin" is ambiguous, so the
// doc comments below always say "global admin" or "hub admin".

import type { GlobalRole, MyHubRole, UserPublic } from "@/lib/api";

/** The signed-in user, or nobody. Nobody may do anything. */
type Actor = Pick<UserPublic, "role"> | null | undefined;

/** Global admins and superadmins: the two global roles above `user`. */
function isGlobalAdmin(role: GlobalRole): boolean {
  return role !== "user";
}

// ---- Questions about a user, independent of any hub ----

/** Only global admins and superadmins may create hubs. */
export function canCreateHub(user: Actor): boolean {
  return !!user && isGlobalAdmin(user.role);
}

/** Only global admins and superadmins may list, create and edit users. */
export function canManageUsers(user: Actor): boolean {
  return !!user && isGlobalAdmin(user.role);
}

/** Only a superadmin may change another user's global role. */
export function canChangeGlobalRole(user: Actor): boolean {
  return !!user && user.role === "superadmin";
}

/**
 * Superadmin accounts are protected: nobody may deactivate them or change
 * their global role, not even another superadmin.
 */
export function isProtectedAccount(target: Pick<UserPublic, "role">): boolean {
  return target.role === "superadmin";
}

// ---- Questions about the signed-in user inside the active hub ----

/**
 * Editors and hub admins may create, edit, delete and restore pages.
 * Global admins and superadmins may too, even in hubs they are not members of.
 */
export function canEditPages(myRole: MyHubRole): boolean {
  return isGlobalAdmin(myRole.global_role) || myRole.role === "editor" || myRole.role === "admin";
}

/**
 * Hub admins may change the membership and settings of their hub.
 * Global admins and superadmins may too, even in hubs they are not members of.
 */
export function canManageHub(myRole: MyHubRole): boolean {
  return isGlobalAdmin(myRole.global_role) || myRole.role === "admin";
}
