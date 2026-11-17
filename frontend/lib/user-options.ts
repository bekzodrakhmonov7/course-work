// The one way a user is offered in a picker: one label format for every dialog.

import type { UserPublic } from "@/lib/api";

export interface UserOption {
  value: string;
  label: string;
}

/** A user as a picker option: "Full name (email)", or the email alone for a user without a name. */
export function userOption(user: Pick<UserPublic, "id" | "email" | "full_name">): UserOption {
  return { value: user.id, label: user.full_name ? `${user.full_name} (${user.email})` : user.email };
}

/** The users who may be named hub administrator: a deactivated one would leave the hub without an active one. */
export function activeUserOptions(users: UserPublic[]): UserOption[] {
  return users.filter((u) => u.is_active).map(userOption);
}
