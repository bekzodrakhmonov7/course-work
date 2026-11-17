import { Icon } from "@/components/ui/icon";
import { cn } from "@/lib/utils";

const MIN_LENGTH = 12;
const MAX_LENGTH = 128;

/** Who the password is for. A part that is unknown here is left to the server to check. */
export interface PasswordOwner {
  email?: string | null;
  name?: string | null;
}

/**
 * The first requirement of the password rule that `password` fails, among
 * those a form can check itself: the sentence the server would answer with,
 * or null. The list of unsafe passwords is the server's alone to check.
 */
export function passwordProblem(password: string, owner: PasswordOwner = {}): string | null {
  if (password.length < MIN_LENGTH) return `The password must be at least ${MIN_LENGTH} characters long`;
  if (password.length > MAX_LENGTH) return `The password must be at most ${MAX_LENGTH} characters long`;
  if (containsEmail(password, owner.email)) return "The password must not contain your email address";
  if (containsName(password, owner.name)) return "The password must not contain your name";
  return null;
}

function containsEmail(password: string, email?: string | null): boolean {
  const address = (email ?? "").trim().toLowerCase();
  const localPart = address.includes("@") ? address.slice(0, address.lastIndexOf("@")) : address;
  return localPart !== "" && password.toLowerCase().includes(localPart);
}

function containsName(password: string, name?: string | null): boolean {
  const personName = (name ?? "").trim().toLowerCase();
  return personName !== "" && password.toLowerCase().includes(personName);
}

/** `note` is a requirement this form cannot check: it is stated, never ticked. */
type State = "pending" | "met" | "unmet" | "note";

const checked = (password: string, failed: boolean): State => (!password ? "pending" : failed ? "unmet" : "met");

/**
 * The password rule, shown beside a new-password field and checked as the
 * person types. `email` and `name` are whatever the form knows of the person;
 * leave `email` out where the form does not know the address.
 */
export function PasswordRequirements({ password, email, name }: { password: string } & PasswordOwner) {
  const requirements: { text: string; state: State }[] = [
    {
      text: `${MIN_LENGTH} to ${MAX_LENGTH} characters`,
      state: checked(password, password.length < MIN_LENGTH || password.length > MAX_LENGTH),
    },
    {
      text: "Does not contain your email address",
      state: email ? checked(password, containsEmail(password, email)) : "note",
    },
    { text: "Does not contain your name", state: checked(password, containsName(password, name)) },
    { text: "Not on the list of unsafe passwords (checked when you submit)", state: "note" },
  ];

  return (
    <ul aria-label="Password requirements" className="space-y-1 text-sm">
      {requirements.map(({ text, state }) => (
        <li
          key={text}
          data-state={state}
          className={cn(
            "flex items-center gap-1.5",
            state === "met" && "text-[#15803D]",
            state === "unmet" && "text-[#BA1A1A]",
            (state === "pending" || state === "note") && "text-[#6B7280]"
          )}
        >
          <Icon
            name={state === "met" ? "check_circle" : state === "unmet" ? "cancel" : state === "note" ? "info" : "circle"}
            className="text-[16px] shrink-0"
          />
          <span>{text}</span>
          {(state === "met" || state === "unmet") && (
            <span className="sr-only">{state === "met" ? "(met)" : "(not met)"}</span>
          )}
        </li>
      ))}
    </ul>
  );
}
