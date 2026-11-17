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

/** What a refusal says about itself beyond its sentence, as the backend sends it. */
export interface ApiRefusal {
  /** Which refusal this is, e.g. `"password_refused"`. */
  code?: string;
  /** For `"password_refused"`: the requirement of the password rule that failed. */
  requirement?: string;
}

/**
 * The only error the API client throws. `status` is the HTTP status (0 for a
 * network failure); `kind` is what callers branch on; `message` is already
 * fit to show a user. `code` and `requirement` are set only when the backend
 * names them, to tell apart refusals that share a status.
 */
export class ApiError extends Error {
  readonly status: number;
  readonly kind: ApiErrorKind;
  readonly code?: string;
  readonly requirement?: string;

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
  }

  static network(): ApiError {
    return new ApiError("Unable to connect to server. Is the backend running?", 0, "network");
  }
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
