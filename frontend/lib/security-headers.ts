/**
 * The headers every page of the wiki is sent with, so that whatever a page shows (an answer of the model included)
 * cannot run code in the reader's browser or send anything out of the wiki (SR-06).
 */

/**
 * The headers that are the same for every response of the web client.
 *
 * `Referrer-Policy: same-origin`: a signed attachment link and the token of a password reset or an invitation sit in
 * the address of a page, so no other site is ever told the address a reader came from, not even its origin. The
 * wiki's own requests still carry it, which the API reads when a browser sends no `Origin`.
 */
export const fixedSecurityHeaders = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "same-origin" },
];

/**
 * The origin of the wiki's own API when a page has to name it: the API's address is an absolute one on another origin
 * than the page's. Otherwise null, as `'self'` already covers it.
 */
export function apiOriginOutside(apiUrl: string, pageOrigin: string): string | null {
  let url: URL;
  try {
    url = new URL(apiUrl);
  } catch {
    return null;
  }
  // An address written without its scheme ("localhost:8000") parses with the host as a scheme and no origin at all.
  if (url.protocol !== "http:" && url.protocol !== "https:") return null;
  return url.origin === pageOrigin ? null : url.origin;
}

/**
 * The content security policy of one page.
 *
 * - `nonce` marks the scripts the wiki itself put on this page; with `'strict-dynamic'` only they, and what they
 *   load, run. Browsers that know `'strict-dynamic'` ignore `'self'` beside it; older ones fall back on it.
 * - `apiOrigin` is the wiki's own API, when it answers on another origin than the page: chat answers stream straight
 *   from it, as the proxy of the web client would hold a stream back. It is the only origin but the page's own that
 *   requests may go to.
 * - Images are the wiki's own files and attachments, which a page shows from `blob:` addresses it made itself.
 * - Style attributes are allowed: the icons and highlighted code set them. A style cannot run code, and it can load
 *   nothing from outside, as images and fonts are held to the wiki.
 * - `dev` adds what a development server needs to reload a page as its code changes, and is never set in production.
 */
export function contentSecurityPolicy({
  nonce,
  dev,
  apiOrigin,
}: {
  nonce: string;
  dev: boolean;
  apiOrigin: string | null;
}): string {
  const directives: [string, string[]][] = [
    ["default-src", ["'self'"]],
    ["script-src", ["'self'", `'nonce-${nonce}'`, "'strict-dynamic'", ...(dev ? ["'unsafe-eval'"] : [])]],
    ["style-src", ["'self'", "'unsafe-inline'"]],
    ["img-src", ["'self'", "blob:"]],
    ["font-src", ["'self'"]],
    ["connect-src", ["'self'", ...(apiOrigin ? [apiOrigin] : []), ...(dev ? ["ws:"] : [])]],
    ["object-src", ["'none'"]],
    ["base-uri", ["'self'"]],
    ["form-action", ["'self'"]],
    ["frame-ancestors", ["'none'"]],
  ];
  return directives.map(([name, sources]) => `${name} ${sources.join(" ")}`).join("; ");
}
