import { Icon } from "@/components/ui/icon";
import { cn } from "@/lib/utils";
import {
  PASSWORD_MAX_LENGTH,
  PASSWORD_MIN_LENGTH,
  containsEmail,
  containsName,
} from "@/lib/password-rule";

type RequirementState = "pending" | "met" | "unmet";

interface PasswordRequirementsProps {
  /** The password as typed so far. */
  password: string;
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
 * The password requirements, each marked as met or unmet while the person
 * types. Put it under the field for a new password. What cannot be judged
 * here stays unjudged until the API refuses the password and the caller
 * passes `refused`: whether the password is on the list of unsafe passwords,
 * and whether it contains an email address or a name the page was not given.
 */
export function PasswordRequirements({ password, email, name, refused }: PasswordRequirementsProps) {
  const judge = (unmet: boolean): RequirementState => (password === "" ? "pending" : unmet ? "unmet" : "met");
  /** A requirement about a part of the owner; `known` is whether the page was given that part. */
  const aboutOwner = (text: string, known: boolean, contained: boolean, refusedForIt: boolean) =>
    known || refusedForIt
      ? { text, state: judge(contained || refusedForIt) }
      : { text: `${text} ${CHECKED_ON_SUBMIT}`, state: "pending" as const };
  const tooShortOrLong = password.length < PASSWORD_MIN_LENGTH || password.length > PASSWORD_MAX_LENGTH;

  const requirements: { text: string; state: RequirementState }[] = [
    {
      text: `${PASSWORD_MIN_LENGTH} to ${PASSWORD_MAX_LENGTH} characters long`,
      state: judge(tooShortOrLong || refused === "too_short" || refused === "too_long"),
    },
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
            state === "met" && "text-[#15803D]",
            state === "unmet" && "text-destructive",
            state === "pending" && "text-secondary"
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
