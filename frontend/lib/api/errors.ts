export type ApiErrorKind =
  | "network"
  | "unauthorized"
  | "forbidden"
  | "not_found"
  | "conflict"
  | "validation"
  | "server"
  | "unknown";

/** What an error response carried besides its message, as the API sent it. */
export type ApiErrorBody = Readonly<Record<string, unknown>>;

/**
 * The only error the API client throws. `status` is the HTTP status (0 for a
 * network failure); `kind` is what callers branch on; `message` is already
 * fit to show a user. `code` names a refusal the API gives a code of its own,
 * for callers that must tell it from others of the same status; whatever else
 * the response carried is in `body`.
 */
export class ApiError extends Error {
  readonly status: number;
  readonly kind: ApiErrorKind;
  readonly body: ApiErrorBody;

  constructor(message: string, status: number, kind: ApiErrorKind = kindForStatus(status), body: ApiErrorBody = {}) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.kind = kind;
    this.body = body;
  }

  get code(): string | null {
    return typeof this.body.code === "string" ? this.body.code : null;
  }

  static network(): ApiError {
    return new ApiError("Unable to connect to server. Is the backend running?", 0, "network");
  }
}

/** The user a refused invitation names: the address belongs to them and they are deactivated. */
export interface DeactivatedUser {
  id: string;
  email: string;
  full_name: string | null;
}

export const USER_DEACTIVATED = "user_deactivated";

/**
 * The deactivated user whose address was invited, when that is why `err` was
 * thrown; null for every other error, the refusal for an active user included.
 */
export function deactivatedUserIn(err: unknown): DeactivatedUser | null {
  if (!(err instanceof ApiError) || err.code !== USER_DEACTIVATED) return null;
  const user = err.body.user as Partial<DeactivatedUser> | null | undefined;
  if (!user || typeof user.id !== "string" || typeof user.email !== "string") return null;
  return { id: user.id, email: user.email, full_name: typeof user.full_name === "string" ? user.full_name : null };
}

export function kindForStatus(status: number): ApiErrorKind {
  if (status === 0) return "network";
  if (status === 401) return "unauthorized";
  if (status === 403) return "forbidden";
  if (status === 404) return "not_found";
  if (status === 409) return "conflict";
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
