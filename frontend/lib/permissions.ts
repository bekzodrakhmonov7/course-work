// Every "may this person do X?" question the UI asks, in one place.
// Pure functions over the API's role shapes; no React, no fetching.
//
// Vocabulary (GLOSSARY.md): a User has one Global role. A System administrator
// is a user whose global role is `admin`. A Member has a Hub role in one hub
// (`viewer`, `editor`, `admin`; the last is a hub administrator). Inside a hub the
// hub role alone decides: the global role gives nothing there (docs/adr/0008).
// System administrators are peers: none has more standing than another.

import type { GlobalRole, HubPublic, MyHubRole, PagePublic, UserPublic } from "@/lib/api";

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

/**
 * Only system administrators have the admin area: they list, invite and edit
 * users, and see the hub directory, the list of every hub.
 */
export function canSeeAdminArea(user: Actor): boolean {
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

/** May `actor` reset `target`'s authenticator? By the same rule, and only when there is one to reset. */
export function canResetAuthenticator(actor: Actor, target: Pick<UserPublic, "id" | "has_authenticator">): boolean {
  return target.has_authenticator && canChangeGlobalRoleAndActiveState(actor, target);
}

// ---- Questions about a hub ----

/** Is the hub archived? An archived hub is read-only and takes no question. */
export function isArchived<H extends { archived_at: string | null }>(hub: H): hub is H & { archived_at: string } {
  return hub.archived_at !== null;
}

// ---- Questions about the signed-in user inside the active hub ----

/**
 * Editors and hub administrators may create, edit and restore pages and their attachments, unless the hub is
 * archived: an archived hub is read-only for everyone. Moving and deleting a page: `canDisposeOfPage`.
 */
export function canEditPages(myRole: MyHubRole, hub: Pick<HubPublic, "archived_at">): boolean {
  return !isArchived(hub) && (myRole.role === "editor" || myRole.role === "admin");
}

/**
 * May `user` move and delete `page`? A hub administrator may, for any page; an editor, for a page they created
 * (docs/adr/0012). A page with no recorded creator is for hub administrators only. Nobody may in an archived hub.
 */
export function canDisposeOfPage(
  user: Actor,
  myRole: MyHubRole,
  hub: Pick<HubPublic, "archived_at">,
  page: Pick<PagePublic, "created_by_id">
): boolean {
  if (!user || !canEditPages(myRole, hub)) return false;
  return myRole.role === "admin" || page.created_by_id === user.id;
}

/**
 * Hub administrators and editors have the list of the hub's deleted pages, archived hub or not: each sees there the
 * deleted pages they may restore.
 */
export function canSeeDeletedPages(myRole: MyHubRole): boolean {
  return myRole.role === "admin" || myRole.role === "editor";
}

/** Those with the list restore the deleted pages on it, unless the hub is archived: nothing is restored there. */
export function canRestoreDeletedPages(myRole: MyHubRole, hub: Pick<HubPublic, "archived_at">): boolean {
  return !isArchived(hub) && canSeeDeletedPages(myRole);
}

/** Hub administrators may change the membership and settings of their hub, archived or not. */
export function canManageHub(myRole: MyHubRole): boolean {
  return myRole.role === "admin";
}

/** Editors and hub administrators read the hub's gap report, archived hub or not; viewers do not. */
export function canSeeGapReport(myRole: MyHubRole): boolean {
  return myRole.role === "admin" || myRole.role === "editor";
}

/** Hub administrators read the hub's question records, archived hub or not; editors and viewers do not. */
export function canSeeQuestionRecords(myRole: MyHubRole): boolean {
  return myRole.role === "admin";
}

/** Hub administrators have the hub's "needs attention" list, archived hub or not. */
export function canSeeNeedsAttention(myRole: MyHubRole): boolean {
  return myRole.role === "admin";
}

/** Those with the list try its versions again and take them off it, unless the hub is archived. */
export function canActOnNeedsAttention(myRole: MyHubRole, hub: Pick<HubPublic, "archived_at">): boolean {
  return !isArchived(hub) && canSeeNeedsAttention(myRole);
}

/**
 * Editors and hub administrators see the index status of attachments, such as "not searchable",
 * archived hub or not; viewers do not.
 */
export function canSeeIndexStatus(myRole: MyHubRole): boolean {
  return myRole.role === "editor" || myRole.role === "admin";
}
