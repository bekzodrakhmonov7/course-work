/**
 * Resolution of attachment references into something an `<img>` can show.
 *
 * An attachment's bytes leave the wiki by one route, which checks the session
 * and the caller's membership of the hub on every request. An `<img>` cannot
 * send the session, so the image is fetched with it and shown from an object
 * URL: a `blob:` URL that works in this document only and is no use to anyone
 * it is copied to.
 *
 * `planResolution` is pure: given what a DOM walk found, which attachments the
 * page owns, and the cache, it says what to do. `createAttachmentResolver`
 * owns the cache, the object URLs and the one seam to the outside world,
 * `fetchBytes`, so the real API client and the fake adapter plug in equally.
 */
import { isApiError } from "@/lib/api";

export type RefKind = "image" | "link";

/** One attachment reference found in rendered content. */
export interface FoundRef {
  id: string;
  kind: RefKind;
}

export interface ResolutionCache {
  /** Object URLs of the images fetched so far, by attachment id. */
  urls: Map<string, string>;
  /** Ids the page does not own any more (404/403 from the API). Terminal. */
  unavailable: Set<string>;
  /**
   * Ids the page owns whose bytes are not an image. Terminal, and only image
   * references to it are unavailable; a file link to the same attachment
   * still downloads.
   */
  notAnImage: Set<string>;
  /** Ids with a request for their bytes in flight. */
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
    urls: new Map(),
    unavailable: new Set(),
    notAnImage: new Set(),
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
    // A known file link needs no bytes until it is clicked.
    if (ref.kind === "link") continue;

    if (cache.notAnImage.has(ref.id)) {
      plan.unavailable.push(ref);
      continue;
    }

    const url = cache.urls.get(ref.id);
    if (url !== undefined) {
      if (!seenSetSrc.has(ref.id)) {
        seenSetSrc.add(ref.id);
        plan.setSrc.push({ id: ref.id, url });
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

/** The attachment's bytes, fetched with the session; the blob's type is the attachment's content type. */
export type FetchBytes = (attachmentId: string) => Promise<Blob>;

export interface AttachmentResolver {
  plan(refs: readonly FoundRef[], knownIds: ReadonlySet<string>): ResolvePlan;
  /** Fetches the images `ids`, records the outcome, returns the object URL of each that resolved. */
  fetch(ids: readonly string[]): Promise<Map<string, string>>;
  /**
   * Lets go of the image of one attachment and forgets what was learned of it, so that the next plan
   * fetches it again: for an attachment that has a new current version. A fetch of it in flight is dropped.
   */
  forget(id: string): void;
  /**
   * Lets go of every image fetched so far and forgets what was learned. Call
   * when the content is no longer shown. The resolver can be used again.
   */
  dispose(): void;
}

export interface ResolverOptions {
  now?: () => number;
  /** Pause after a transient failure. Default 30 seconds. */
  retryDelayMs?: number;
  /** Makes the URL an `<img>` shows a blob from. Default `URL.createObjectURL`. */
  createUrl?: (blob: Blob) => string;
  /** Lets go of a URL `createUrl` made. Default `URL.revokeObjectURL`. */
  revokeUrl?: (url: string) => void;
}

export function createAttachmentResolver(
  fetchBytes: FetchBytes,
  options: ResolverOptions = {}
): AttachmentResolver {
  const now = options.now ?? Date.now;
  const retryDelayMs = options.retryDelayMs ?? 30 * 1000;
  const createUrl = options.createUrl ?? ((blob: Blob) => URL.createObjectURL(blob));
  const revokeUrl = options.revokeUrl ?? ((url: string) => URL.revokeObjectURL(url));
  const cache = createResolutionCache();
  const inFlight = new Map<string, Promise<string | null>>();
  /** Counts disposals: a fetch that began before the latest one has nowhere to put its image. */
  let epoch = 0;
  /** Counts how often each attachment was forgotten: a fetch begun before brings an earlier version. */
  const forgotten = new Map<string, number>();
  const stale = (id: string, begunIn: number, forgottenBefore: number) =>
    begunIn !== epoch || (forgotten.get(id) ?? 0) !== forgottenBefore;

  async function fetchOne(id: string): Promise<string | null> {
    const begunIn = epoch;
    const forgottenBefore = forgotten.get(id) ?? 0;
    try {
      const blob = await fetchBytes(id);
      if (stale(id, begunIn, forgottenBefore)) return null;
      if (!blob.type.startsWith("image/")) {
        cache.notAnImage.add(id);
        return null;
      }
      const url = createUrl(blob);
      cache.urls.set(id, url);
      cache.retryAfter.delete(id);
      return url;
    } catch (err) {
      if (stale(id, begunIn, forgottenBefore)) return null;
      if (isApiError(err, "not_found") || isApiError(err, "forbidden")) {
        cache.unavailable.add(id);
      } else {
        // An expired session, a rate limit, a server or network failure: any of these may pass.
        cache.retryAfter.set(id, now() + retryDelayMs);
        console.error("Failed to fetch attachment image:", id, err);
      }
      return null;
    } finally {
      if (!stale(id, begunIn, forgottenBefore)) {
        cache.pending.delete(id);
        inFlight.delete(id);
      }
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
    forget: (id) => {
      forgotten.set(id, (forgotten.get(id) ?? 0) + 1);
      const url = cache.urls.get(id);
      if (url !== undefined) revokeUrl(url);
      cache.urls.delete(id);
      cache.unavailable.delete(id);
      cache.notAnImage.delete(id);
      cache.pending.delete(id);
      cache.retryAfter.delete(id);
      inFlight.delete(id);
    },
    dispose: () => {
      epoch += 1;
      for (const url of cache.urls.values()) revokeUrl(url);
      cache.urls.clear();
      cache.unavailable.clear();
      cache.notAnImage.clear();
      cache.pending.clear();
      cache.retryAfter.clear();
      inFlight.clear();
    },
  };
}
