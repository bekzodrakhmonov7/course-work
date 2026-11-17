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
  /** Whose password it is, as far as the page knows. */
  email?: string | null;
  name?: string | null;
  /**
   * The `requirement` of the API's `password_refused` answer, while the
   * password shown is still the one that was refused. The caller drops it
   * once the person edits the password.
   */
  refused?: string | null;
}

const ICONS: Record<RequirementState, string> = {
  pending: "radio_button_unchecked",
  met: "check_circle",
  unmet: "cancel",
};

/**
 * The password requirements, each marked as met or unmet while the person
 * types. Put it under the field for a new password. Whether the password is
 * on the list of unsafe passwords is not known here: that line stays unjudged
 * until the API refuses the password and the caller passes `refused`.
 */
export function PasswordRequirements({ password, email, name, refused }: PasswordRequirementsProps) {
  const judge = (unmet: boolean): RequirementState => (password === "" ? "pending" : unmet ? "unmet" : "met");
  const tooShortOrLong = password.length < PASSWORD_MIN_LENGTH || password.length > PASSWORD_MAX_LENGTH;
  const unsafe = refused === "unsafe";

  const requirements: { text: string; state: RequirementState }[] = [
    {
      text: `${PASSWORD_MIN_LENGTH} to ${PASSWORD_MAX_LENGTH} characters long`,
      state: judge(tooShortOrLong || refused === "too_short" || refused === "too_long"),
    },
    {
      text: "Does not contain your email address",
      state: judge(containsEmail(password, email) || refused === "contains_email"),
    },
    {
      text: "Does not contain your name",
      state: judge(containsName(password, name) || refused === "contains_name"),
    },
    unsafe
      ? { text: "Is on the list of unsafe passwords, choose another one", state: "unmet" }
      : { text: "Is not on the list of unsafe passwords (checked when you submit)", state: "pending" },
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
