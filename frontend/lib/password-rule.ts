/**
 * The password rule as far as a page can judge it while the person types: the
 * length in force, and not containing a word of their email address or name.
 * Whether the password is on the list of unsafe passwords only the backend
 * knows, and it says so after the form is submitted. The backend's rule is the
 * one that decides (`course_work/password_rule.py`); this mirrors it so the form
 * can show the requirements early. The lengths are a wiki-wide setting the page
 * reads from the API; until they are known the length is not judged here.
 */

import type { PasswordRule } from "./api/types";

/** The requirement a refused password failed, as the API names it in `requirement`. */
export type PasswordRequirement = "too_short" | "too_long" | "unsafe" | "contains_email" | "contains_name";

/** The sentence the backend sends with a refusal for `requirement`, under the lengths `rule`. */
export function passwordRefusal(requirement: PasswordRequirement, rule: PasswordRule | null): string {
  switch (requirement) {
    case "too_short":
      return `The password must be at least ${rule?.shortest} characters long`;
    case "too_long":
      return `The password must be at most ${rule?.longest} characters long`;
    case "unsafe":
      return "The password is on the list of unsafe passwords";
    case "contains_email":
      return "The password must not contain your email address";
    case "contains_name":
      return "The password must not contain your name";
  }
}

/** Whose password it is. Either part may be unknown to the page. */
export interface PasswordOwner {
  email?: string | null;
  name?: string | null;
}

/**
 * The first requirement `password` fails among those a page can judge, the
 * length by `rule` once it is known, or `null` when it fails none of them.
 * Never `"unsafe"`.
 */
export function refusedRequirement(
  password: string,
  owner: PasswordOwner,
  rule: PasswordRule | null
): Exclude<PasswordRequirement, "unsafe"> | null {
  if (rule && password.length < rule.shortest) return "too_short";
  if (rule && password.length > rule.longest) return "too_long";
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
