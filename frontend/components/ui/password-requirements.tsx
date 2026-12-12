import { useEffect, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { Icon } from "@/components/ui/icon";
import { cn } from "@/lib/utils";
import type { PasswordRule } from "@/lib/api";
import { containsEmail, containsName } from "@/lib/password-rule";

type RequirementState = "pending" | "met" | "unmet";

interface PasswordRequirementsProps {
  /** The password as typed so far. */
  password: string;
  /** The lengths in force (`usePasswordRule`); null until they are known, when the length is not judged. */
  rule: PasswordRule | null;
  /**
   * Whose password it is. Leave out the part the page does not know: its
   * requirement then stays unjudged until the API refuses the password for it.
   * `null` is a user who has no name, which is known.
   */
  email?: string | null;
  name?: string | null;
  /**
   * The `requirement` of the API's `password_refused` answer, while the
   * password shown is still the one that was refused. The caller drops it
   * once the person edits the password.
   */
  refused?: string | null;
}

/** Ends the line of a requirement only the API can judge. */
const CHECKED_ON_SUBMIT = "(checked when you submit)";

const ICONS: Record<RequirementState, string> = {
  pending: "radio_button_unchecked",
  met: "check_circle",
  unmet: "cancel",
};

/**
 * The shortest and the longest password that may be set now, read from the API once; null until it answers, or when
 * it cannot, and the API then judges the length when the form is submitted.
 */
export function usePasswordRule(): PasswordRule | null {
  const { passwordRule } = useAuth();
  const [rule, setRule] = useState<PasswordRule | null>(null);
  useEffect(() => {
    let current = true;
    passwordRule().then(
      (read) => current && setRule(read),
      () => {}
    );
    return () => {
      current = false;
    };
  }, [passwordRule]);
  return rule;
}

/**
 * The password requirements, each marked as met or unmet while the person
 * types. Put it under the field for a new password. What cannot be judged
 * here stays unjudged until the API refuses the password and the caller
 * passes `refused`: whether the password is on the list of unsafe passwords,
 * and whether it contains an email address or a name the page was not given.
 */
export function PasswordRequirements({ password, rule, email, name, refused }: PasswordRequirementsProps) {
  const judge = (unmet: boolean): RequirementState => (password === "" ? "pending" : unmet ? "unmet" : "met");
  /** A requirement about a part of the owner; `known` is whether the page was given that part. */
  const aboutOwner = (text: string, known: boolean, contained: boolean, refusedForIt: boolean) =>
    known || refusedForIt
      ? { text, state: judge(contained || refusedForIt) }
      : { text: `${text} ${CHECKED_ON_SUBMIT}`, state: "pending" as const };
  const refusedForLength = refused === "too_short" || refused === "too_long";

  const requirements: { text: string; state: RequirementState }[] = [
    rule
      ? {
          text: `${rule.shortest} to ${rule.longest} characters long`,
          state: judge(password.length < rule.shortest || password.length > rule.longest || refusedForLength),
        }
      : refusedForLength
        ? { text: "Is not the right length", state: "unmet" }
        : { text: `Is the right length ${CHECKED_ON_SUBMIT}`, state: "pending" },
    aboutOwner(
      "Does not contain your email address",
      email !== undefined,
      containsEmail(password, email),
      refused === "contains_email"
    ),
    aboutOwner(
      "Does not contain your name",
      name !== undefined,
      containsName(password, name),
      refused === "contains_name"
    ),
    refused === "unsafe"
      ? { text: "Is on the list of unsafe passwords, choose another one", state: "unmet" }
      : { text: `Is not on the list of unsafe passwords ${CHECKED_ON_SUBMIT}`, state: "pending" },
  ];

  return (
    <ul aria-label="Password requirements" className="space-y-1 text-sm">
      {requirements.map(({ text, state }) => (
        <li
          key={text}
          data-state={state}
          className={cn(
            "flex items-start gap-1.5",
            state === "met" && "text-success",
            state === "unmet" && "text-danger",
            state === "pending" && "text-fg-muted"
          )}
        >
          <span aria-hidden="true" className="mt-0.5 shrink-0">
            <Icon name={ICONS[state]} className="text-[16px]" />
          </span>
          <span>{text}</span>
        </li>
      ))}
    </ul>
  );
}
