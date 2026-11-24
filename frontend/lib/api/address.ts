/**
 * The address of the wiki's API as the web client was built with it (`NEXT_PUBLIC_API_URL`).
 *
 * - Deployed, it is the relative `/api`: the reverse proxy passes what is under `/api` of the wiki's one address to
 *   the API, so every request, a streamed answer included, goes to the origin the page came from, and the build
 *   carries no domain.
 * - In development it is the absolute address of the API on a port of its own: the web client passes ordinary
 *   requests on to it from its own `/api`, and streamed answers go to it directly.
 */

/** The address as the client uses it: without a slash at its end. */
export function apiAddress(configured: string): string {
  return configured.replace(/\/+$/, "");
}

/**
 * The address this build was given, the development one when it was given none. Written as one expression of the
 * variable and the default, so that a build given an address keeps no trace of the default.
 */
export const builtApiAddress = apiAddress(process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000");

/**
 * What the web client passes on to the API from its own `/api`.
 *
 * Nothing when the address is relative: the reverse proxy answers `/api` before the web client is asked, and a rule
 * from `/api` to `/api` would only send a request back to where it came from.
 */
export function apiProxyRules(address: string): { source: string; destination: string }[] {
  if (!/^https?:\/\//.test(address)) return [];
  return [{ source: "/api/:path*", destination: `${address}/:path*` }];
}
