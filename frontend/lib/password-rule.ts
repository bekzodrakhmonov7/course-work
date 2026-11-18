/**
 * The password rule as far as a page can judge it while the person types: the
 * length, and not containing a word of their email address or name. Whether the
 * password is on the list of unsafe passwords only the backend knows, and it
 * says so after the form is submitted. The backend's rule is the one that
 * decides (`course_work/password_rule.py`); this mirrors it so the form can
 * show the requirements early.
 */

export const PASSWORD_MIN_LENGTH = 12;
export const PASSWORD_MAX_LENGTH = 128;

/** The requirement a refused password failed, as the API names it in `requirement`. */
export type PasswordRequirement = "too_short" | "too_long" | "unsafe" | "contains_email" | "contains_name";

/** The sentence the backend sends with each refusal. */
export const PASSWORD_REFUSALS: Record<PasswordRequirement, string> = {
  too_short: `The password must be at least ${PASSWORD_MIN_LENGTH} characters long`,
  too_long: `The password must be at most ${PASSWORD_MAX_LENGTH} characters long`,
  unsafe: "The password is on the list of unsafe passwords",
  contains_email: "The password must not contain your email address",
  contains_name: "The password must not contain your name",
};

/** Whose password it is. Either part may be unknown to the page. */
export interface PasswordOwner {
  email?: string | null;
  name?: string | null;
}

/**
 * The first requirement `password` fails among those a page can judge, or
 * `null` when it fails none of them. Never `"unsafe"`.
 */
export function refusedRequirement(
  password: string,
  owner: PasswordOwner = {}
): Exclude<PasswordRequirement, "unsafe"> | null {
  if (password.length < PASSWORD_MIN_LENGTH) return "too_short";
  if (password.length > PASSWORD_MAX_LENGTH) return "too_long";
  if (containsEmail(password, owner.email)) return "contains_email";
  if (containsName(password, owner.name)) return "contains_name";
  return null;
}

/** Shorter parts of a name or an address are not looked for in a password. */
const MIN_WORD_LENGTH = 4;

/** Whether `password` contains a word of `text`: a run of letters and digits at least four characters long. */
function containsAWordOf(text: string, password: string): boolean {
  const lowered = password.toLowerCase();
  return text
    .toLowerCase()
    .split(/[^\p{L}\p{N}]+/u)
    .some((word) => word.length >= MIN_WORD_LENGTH && lowered.includes(word));
}

/** Whether `password` contains a word of the part of the address before the "@", whatever the letter case. */
export function containsEmail(password: string, email: string | null | undefined): boolean {
  const address = (email ?? "").trim();
  const at = address.lastIndexOf("@");
  return containsAWordOf(at > 0 ? address.slice(0, at) : address, password);
}

/** Whether `password` contains a word of the person's name, whatever the letter case. */
export function containsName(password: string, name: string | null | undefined): boolean {
  return containsAWordOf(name ?? "", password);
}
