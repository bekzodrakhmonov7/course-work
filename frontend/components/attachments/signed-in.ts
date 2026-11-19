import { ApiError, type ApiClient } from "@/lib/api";

/** The client of the session, for a request about attachments; without one, refused as the server refuses it. */
export function signedIn(api: ApiClient | null): ApiClient {
  if (!api) throw new ApiError("Authentication required", 401);
  return api;
}
