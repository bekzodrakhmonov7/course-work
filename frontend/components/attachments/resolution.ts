/**
 * Resolution of attachment references into signed links.
 *
 * `planResolution` is pure: given what a DOM walk found, which attachments the
 * page owns, and the cache, it says what to do. `createAttachmentResolver`
 * owns the cache and the one seam to the outside world, `fetchSignedUrl`,
 * so the real API client and the fake adapter plug in equally.
 */
import { isApiError } from "@/lib/api";

export type RefKind = "image" | "link";

/** One attachment reference found in rendered content. */
export interface FoundRef {
  id: string;
  kind: RefKind;
}

export interface SignedLinkEntry {
  url: string;
  /** Epoch ms after which the link is no longer used, even if still valid. */
  freshUntil: number;
}

export interface ResolutionCache {
  links: Map<string, SignedLinkEntry>;
  /** Ids the page does not own any more (404/403 from the API). Terminal. */
  unavailable: Set<string>;
  /**
   * Ids the page owns but the API makes no signed link for (see `isRefusal`):
   * the attachment is not an image. Terminal, and only image references to it
   * are unavailable; a file link to the same attachment still downloads.
   */
  noSignedLink: Set<string>;
  /** Ids with a signed-link request in flight. */
  pending: Set<string>;
  /** Ids that failed transiently, with the epoch ms before which not to retry. */
  retryAfter: Map<string, number>;
}

export interface ResolvePlan {
  setSrc: { id: string; url: string }[];
  fetch: string[];
  unavailable: FoundRef[];
}

export function createResolutionCache(): ResolutionCache {
  return {
    links: new Map(),
    unavailable: new Set(),
    noSignedLink: new Set(),
    pending: new Set(),
    retryAfter: new Map(),
  };
}

export function planResolution(
  refs: readonly FoundRef[],
  knownIds: ReadonlySet<string>,
  cache: ResolutionCache,
  now: number
): ResolvePlan {
  const plan: ResolvePlan = { setSrc: [], fetch: [], unavailable: [] };
  const seenSetSrc = new Set<string>();
  const seenFetch = new Set<string>();

  for (const ref of refs) {
    if (!knownIds.has(ref.id) || cache.unavailable.has(ref.id)) {
      plan.unavailable.push(ref);
      continue;
    }
    // A known file link needs no signed link until it is clicked.
    if (ref.kind === "link") continue;

    if (cache.noSignedLink.has(ref.id)) {
      plan.unavailable.push(ref);
      continue;
    }

    const cached = cache.links.get(ref.id);
    if (cached && now < cached.freshUntil) {
      if (!seenSetSrc.has(ref.id)) {
        seenSetSrc.add(ref.id);
        plan.setSrc.push({ id: ref.id, url: cached.url });
      }
      continue;
    }
    if (cache.pending.has(ref.id)) continue;
    const retryAt = cache.retryAfter.get(ref.id);
    if (retryAt !== undefined && now < retryAt) continue;
    if (!seenFetch.has(ref.id)) {
      seenFetch.add(ref.id);
      plan.fetch.push(ref.id);
    }
  }
  return plan;
}

export interface SignedLinkResponse {
  url: string;
  /** Seconds the link stays valid; falls back to ten minutes when absent. */
  expires_in?: number;
}

export type FetchSignedUrl = (attachmentId: string) => Promise<SignedLinkResponse>;

/**
 * Whether the API said no in a way that asking again will not change, as it
 * does for an attachment that is not an image and so gets no signed link at
 * all. An expired session (401), a timeout (408) and a rate limit (429) pass,
 * as server and network failures do, so those are retried.
 */
function isRefusal(err: unknown): boolean {
  if (!isApiError(err)) return false;
  return err.status >= 400 && err.status < 500 && ![401, 408, 429].includes(err.status);
}

export interface AttachmentResolver {
  plan(refs: readonly FoundRef[], knownIds: ReadonlySet<string>): ResolvePlan;
  /** Fetches signed links for `ids`, records the outcome, returns what resolved. */
  fetch(ids: readonly string[]): Promise<Map<string, string>>;
}

export interface ResolverOptions {
  now?: () => number;
  /** Used when the response has no `expires_in`. Default ten minutes. */
  fallbackTtlMs?: number;
  /** Share of `expires_in` after which a link is refreshed. Default 0.8. */
  freshFraction?: number;
  /** Pause after a transient failure. Default 30 seconds. */
  retryDelayMs?: number;
}

export function createAttachmentResolver(
  fetchSignedUrl: FetchSignedUrl,
  options: ResolverOptions = {}
): AttachmentResolver {
  const now = options.now ?? Date.now;
  const fallbackTtlMs = options.fallbackTtlMs ?? 10 * 60 * 1000;
  const freshFraction = options.freshFraction ?? 0.8;
  const retryDelayMs = options.retryDelayMs ?? 30 * 1000;
  const cache = createResolutionCache();
  const inFlight = new Map<string, Promise<string | null>>();

  async function fetchOne(id: string): Promise<string | null> {
    try {
      const res = await fetchSignedUrl(id);
      const ttlMs = res.expires_in !== undefined ? res.expires_in * 1000 * freshFraction : fallbackTtlMs;
      cache.links.set(id, { url: res.url, freshUntil: now() + ttlMs });
      cache.retryAfter.delete(id);
      return res.url;
    } catch (err) {
      if (isApiError(err, "not_found") || isApiError(err, "forbidden")) {
        cache.unavailable.add(id);
      } else if (isRefusal(err)) {
        cache.noSignedLink.add(id);
      } else {
        cache.retryAfter.set(id, now() + retryDelayMs);
        console.error("Failed to resolve attachment signed link:", id, err);
      }
      return null;
    } finally {
      cache.pending.delete(id);
      inFlight.delete(id);
    }
  }

  return {
    plan: (refs, knownIds) => planResolution(refs, knownIds, cache, now()),
    fetch: async (ids) => {
      const results = await Promise.all(
        Array.from(new Set(ids)).map(async (id) => {
          let promise = inFlight.get(id);
          if (!promise) {
            cache.pending.add(id);
            promise = fetchOne(id);
            inFlight.set(id, promise);
          }
          return [id, await promise] as const;
        })
      );
      const resolved = new Map<string, string>();
      for (const [id, url] of results) if (url !== null) resolved.set(id, url);
      return resolved;
    },
  };
}
