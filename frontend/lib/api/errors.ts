export type ApiErrorKind =
  | "network"
  | "unauthorized"
  | "forbidden"
  | "not_found"
  | "conflict"
  // What was asked for existed and cannot be used any more: an invitation link that is no longer valid.
  | "gone"
  | "validation"
  | "server"
  | "unknown";

/** The user a refused invitation names: the address belongs to them and they are deactivated. */
export interface DeactivatedUser {
  id: string;
  email: string;
  full_name: string | null;
}

export const USER_DEACTIVATED = "user_deactivated";

/** The code of the refusal (HTTP 429) that sign-in gives while the address typed is locked out. */
export const LOCKOUT = "lockout";

/** The code of the refusal (HTTP 401) that sign-in gives when the password was right and a code from the authenticator is needed. */
export const CODE_NEEDED = "code_needed";

/** The code of the refusal (HTTP 403) a set-up session gets from everything but setting up an authenticator. */
export const SET_UP_DUE = "set_up_due";

/** The code of the refusal (HTTP 403) of a question from a user who has not acknowledged the AI notice. */
export const AI_NOTICE_NOT_ACKNOWLEDGED = "ai_notice_not_acknowledged";

/** The code of the refusal (HTTP 409) of an acknowledgment of a notice that has changed since it was shown. */
export const AI_NOTICE_CHANGED = "ai_notice_changed";

/** The code of the refusal (HTTP 429) by the general limit of requests per network address. */
export const ADDRESS_RATE = "address_rate";

/** The code of the refusal (HTTP 429) of a question past the questions one person may post in a minute. */
export const QUESTION_RATE = "question_rate";

/** The code of the refusal (HTTP 429) of a question from a person who has used their tokens of the UTC day. */
export const USER_DAILY_TOKENS = "user_daily_tokens";

/** The code of the refusal (HTTP 429) of a question in a hub that has used its tokens of the UTC day. */
export const HUB_DAILY_TOKENS = "hub_daily_tokens";

/** The code of the refusal (HTTP 422) of a question longer than a question may be; it has no time to try again. */
export const QUESTION_LENGTH = "question_length";

/**
 * The code of the refusal (HTTP 429) of a save, a restore, a new page or an upload in a hub that has as many versions
 * waiting to be indexed as it may have. It has no time to try again: the server's sentence, with its numbers, is shown.
 */
export const INDEXING_QUEUE = "indexing_queue";

/** The numbers a refusal by a limit names, each a field of the server's answer. */
export interface LimitNumbers {
  /** For `"question_rate"`: how many questions a person may post in a minute. */
  questions?: number;
}

/**
 * The sentence of each refusal by a limit the client knows, with the time from which the person may try again in
 * their own time zone; null when the server's answer lacks a number it needs. The server's sentence names the time in UTC.
 */
const LIMIT_SENTENCES: Record<string, (time: string, numbers: LimitNumbers) => string | null> = {
  [ADDRESS_RATE]: (time) => `Too many requests from your network. Try again at ${time}.`,
  [QUESTION_RATE]: (time, { questions }) =>
    questions === undefined
      ? null
      : `You have asked ${questions} questions in the last minute. You can ask again at ${time}.`,
  [USER_DAILY_TOKENS]: (time) => `You have used today's allowance of the assistant. You can ask again at ${time}.`,
  [HUB_DAILY_TOKENS]: (time) => `This hub has used today's allowance of the assistant. You can ask again at ${time}.`,
};

/** The local midnight of the day `days` after that of `moment`, as a time value. */
const localDay = (moment: Date, days = 0) =>
  new Date(moment.getFullYear(), moment.getMonth(), moment.getDate() + days).getTime();

/** `retryAt` in the person's own time: its time of day, and "tomorrow" or the date when it is not today. */
function localTime(retryAt: string): string {
  const moment = new Date(retryAt);
  const time = moment.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  const now = new Date();
  const day = localDay(moment);
  if (day <= localDay(now)) return time;
  if (day === localDay(now, 1)) return `${time} tomorrow`;
  return `${time} on ${moment.toLocaleDateString(undefined, { day: "numeric", month: "long" })}`;
}

/**
 * The sentence of a refusal by a limit, the time put in in local time and the numbers from the server's fields; null
 * for a code it does not know.
 */
export function limitSentence(
  code: string | undefined,
  retryAt: string | null | undefined,
  numbers: LimitNumbers = {}
): string | null {
  const sentence = code ? LIMIT_SENTENCES[code] : undefined;
  if (!sentence || !retryAt) return null;
  return sentence(localTime(retryAt), numbers);
}

/** A refusal by a limit, as the client makes it from the server's answer: its sentence `detail` and numbers. */
export function limitRefusal(code: string, retryAt: string, detail = "", numbers: LimitNumbers = {}): ApiError {
  return new ApiError(limitSentence(code, retryAt, numbers) ?? (detail || "Too many requests"), 429, undefined, {
    code,
    retryAt,
  });
}

/** What a refusal says about itself beyond its sentence, as the backend sends it. */
export interface ApiRefusal {
  /** Which refusal this is, e.g. `"password_refused"`. */
  code?: string;
  /** For `"password_refused"`: the requirement of the password rule that failed. */
  requirement?: string;
  /** For `"user_deactivated"`: the deactivated user who has the invited address. */
  user?: DeactivatedUser;
  /** For `"code_needed"`: for how many days a browser is remembered; null while remembering is switched off. */
  rememberedBrowserDays?: number | null;
  /** For a refusal by a limit: the time (ISO-8601, UTC) from which the person may try again. */
  retryAt?: string | null;
}

/**
 * The only error the API client throws. `status` is the HTTP status (0 for a
 * network failure); `kind` is what callers branch on; `message` is already
 * fit to show a user. `code`, `requirement` and `user` are set only when the
 * backend names them, to tell apart refusals that share a status.
 */
export class ApiError extends Error {
  readonly status: number;
  readonly kind: ApiErrorKind;
  readonly code?: string;
  readonly requirement?: string;
  readonly user?: DeactivatedUser;
  readonly rememberedBrowserDays?: number | null;
  readonly retryAt?: string | null;

  constructor(
    message: string,
    status: number,
    kind: ApiErrorKind = kindForStatus(status),
    refusal: ApiRefusal = {}
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.kind = kind;
    this.code = refusal.code;
    this.requirement = refusal.requirement;
    this.user = refusal.user;
    this.rememberedBrowserDays = refusal.rememberedBrowserDays;
    this.retryAt = refusal.retryAt;
  }

  static network(): ApiError {
    return new ApiError("Unable to connect to server. Is the backend running?", 0, "network");
  }
}

/**
 * The deactivated user whose address was invited, when that is why `err` was
 * thrown; null for every other error, the refusal for an active user included.
 */
export function deactivatedUserIn(err: unknown): DeactivatedUser | null {
  return err instanceof ApiError && err.code === USER_DEACTIVATED ? (err.user ?? null) : null;
}

export function kindForStatus(status: number): ApiErrorKind {
  if (status === 0) return "network";
  if (status === 401) return "unauthorized";
  if (status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
  if (status === 410) return "gone";
  if (status === 422) return "validation";
  if (status >= 500) return "server";
  return "unknown";
}

export function defaultMessageForStatus(status: number): string {
  switch (kindForStatus(status)) {
    case "network":
      return "Unable to connect to server. Is the backend running?";
    case "unauthorized":
      return "Authentication required";
    case "forbidden":
      return "Permission denied";
    case "not_found":
      return "Not found";
    case "conflict":
      return "Conflict — already exists";
    case "gone":
      return "No longer available";
    case "validation":
      return "Invalid request data";
    case "server":
      return "Server error";
    default:
      return `Request failed (HTTP ${status})`;
  }
}

/** Human-readable text for any thrown value, with a caller-supplied fallback. */
export function describeError(err: unknown, fallback: string): string {
  if (err instanceof ApiError) return err.message || fallback;
  if (err instanceof Error && err.message) return err.message;
  return fallback;
}

export function isApiError(err: unknown, kind?: ApiErrorKind): err is ApiError {
  return err instanceof ApiError && (kind === undefined || err.kind === kind);
}

/**
 * Any thrown value as an `ApiError`: a real one passes through, anything else
 * becomes `kind: "unknown"` with `describeError`'s text. Load-state machines
 * (`useResource`, the shell providers) store this so callers branch on `kind`.
 */
export function toApiError(err: unknown, fallback: string): ApiError {
  return err instanceof ApiError ? err : new ApiError(describeError(err, fallback), 0, "unknown");
}
