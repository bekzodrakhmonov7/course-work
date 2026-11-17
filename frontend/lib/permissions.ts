// Every "may this person do X?" question the UI asks, in one place.
// Pure functions over the API's role shapes; no React, no fetching.
//
// Vocabulary (GLOSSARY.md): a User has one Global role. A System administrator
// is a user whose global role is `admin`. A Member has a Hub role in one hub
// (`viewer`, `editor`, `admin`; the last is a hub administrator). System administrators
// act as hub administrator everywhere without being members, and are peers: none has
// more standing than another.

import type { GlobalRole, MyHubRole, UserPublic } from "@/lib/api";

/** The signed-in user, or nobody. Nobody may do anything. */
type Actor = Pick<UserPublic, "id" | "role"> | null | undefined;

/** A system administrator: the global role `admin`. */
function isSystemAdministrator(role: GlobalRole): boolean {
  return role === "admin";
}

// ---- Questions about a user, independent of any hub ----

/** Only system administrators may create hubs. */
export function canCreateHub(user: Actor): boolean {
  return !!user && isSystemAdministrator(user.role);
}

/** Only system administrators may list, create and edit users. */
export function canManageUsers(user: Actor): boolean {
  return !!user && isSystemAdministrator(user.role);
}

/** Only system administrators may see the hub directory, the list of every hub. */
export function canSeeHubDirectory(user: Actor): boolean {
  return !!user && isSystemAdministrator(user.role);
}

/**
 * May `actor` change `target`'s global role and active state?
 * Yes for a system administrator acting on someone else, whatever the
 * target's global role. Nobody may act on themselves.
 */
export function canChangeGlobalRoleAndActiveState(actor: Actor, target: Pick<UserPublic, "id">): boolean {
  return !!actor && isSystemAdministrator(actor.role) && actor.id !== target.id;
}

// ---- Questions about the signed-in user inside the active hub ----

/**
 * Editors and hub administrators may create, edit, delete and restore pages.
 * System administrators may too, even in hubs they are not members of.
 */
export function canEditPages(myRole: MyHubRole): boolean {
  return isSystemAdministrator(myRole.global_role) || myRole.role === "editor" || myRole.role === "admin";
}

/**
 * Hub administrators may change the membership and settings of their hub.
 * System administrators may too, even in hubs they are not members of.
 */
export function canManageHub(myRole: MyHubRole): boolean {
  return isSystemAdministrator(myRole.global_role) || myRole.role === "admin";
}
