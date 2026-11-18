import { describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api";
import {
  createAttachmentResolver,
  createResolutionCache,
  planResolution,
  type FoundRef,
  type ResolverOptions,
} from "./resolution";

const known = new Set(["img-1", "img-2", "doc-1"]);
const img = (id: string): FoundRef => ({ id, kind: "image" });
const link = (id: string): FoundRef => ({ id, kind: "link" });

describe("planResolution", () => {
  it("fetches an image it has never seen", () => {
    const plan = planResolution([img("img-1")], known, createResolutionCache(), 1_000);
    expect(plan).toEqual({ setSrc: [], fetch: ["img-1"], unavailable: [] });
  });

  it("asks for each image id once even when it appears several times", () => {
    const plan = planResolution([img("img-1"), img("img-1")], known, createResolutionCache(), 0);
    expect(plan.fetch).toEqual(["img-1"]);
  });

  it("shows an image it already holds without fetching it again", () => {
    const cache = createResolutionCache();
    cache.urls.set("img-1", "blob:one");
    const plan = planResolution([img("img-1"), img("img-1")], known, cache, 4_999);
    expect(plan).toEqual({ setSrc: [{ id: "img-1", url: "blob:one" }], fetch: [], unavailable: [] });
  });

  it("marks references to attachments the page does not own as unavailable without fetching", () => {
    const plan = planResolution([img("other"), link("other")], known, createResolutionCache(), 0);
    expect(plan.fetch).toEqual([]);
    expect(plan.unavailable).toEqual([
      { id: "other", kind: "image" },
      { id: "other", kind: "link" },
    ]);
  });

  it("marks ids the resolver already found unavailable", () => {
    const cache = createResolutionCache();
    cache.unavailable.add("img-1");
    const plan = planResolution([img("img-1")], known, cache, 0);
    expect(plan.fetch).toEqual([]);
    expect(plan.unavailable).toEqual([{ id: "img-1", kind: "image" }]);
  });

  it("leaves known file links alone: they need no bytes until clicked", () => {
    const plan = planResolution([link("doc-1")], known, createResolutionCache(), 0);
    expect(plan).toEqual({ setSrc: [], fetch: [], unavailable: [] });
  });

  it("does not fetch an id that is already in flight", () => {
    const cache = createResolutionCache();
    cache.pending.add("img-1");
    const plan = planResolution([img("img-1")], known, cache, 0);
    expect(plan.fetch).toEqual([]);
  });

  it("waits out the retry pause after a transient failure", () => {
    const cache = createResolutionCache();
    cache.retryAfter.set("img-1", 10_000);
    expect(planResolution([img("img-1")], known, cache, 9_999).fetch).toEqual([]);
    expect(planResolution([img("img-1")], known, cache, 10_000).fetch).toEqual(["img-1"]);
  });
});

describe("createAttachmentResolver", () => {
  const png = (id: string) => new Blob([id], { type: "image/png" });

  /** Object URLs that name what they were made from, and a record of the ones let go. */
  function objectUrls(): { options: ResolverOptions; revoked: string[]; made: string[] } {
    const urlOf = new Map<Blob, string>();
    const made: string[] = [];
    const revoked: string[] = [];
    return {
      made,
      revoked,
      options: {
        createUrl: (blob) => {
          const url = `blob:test/${made.length + 1}`;
          urlOf.set(blob, url);
          made.push(url);
          return url;
        },
        revokeUrl: (url) => revoked.push(url),
      },
    };
  }

  it("fetches an image's bytes once and shows them from an object URL from then on", async () => {
    const urls = objectUrls();
    const fetchBytes = vi.fn(async (id: string) => png(id));
    const resolver = createAttachmentResolver(fetchBytes, { ...urls.options, now: () => 0 });

    const resolved = await resolver.fetch(["img-1"]);

    expect(fetchBytes).toHaveBeenCalledWith("img-1");
    expect(resolved).toEqual(new Map([["img-1", "blob:test/1"]]));
    expect(resolver.plan([img("img-1")], known)).toEqual({
      setSrc: [{ id: "img-1", url: "blob:test/1" }],
      fetch: [],
      unavailable: [],
    });
    expect(urls.revoked).toEqual([]);
  });

  it("dedupes requests for an id that is already in flight", async () => {
    let release!: () => void;
    const gate = new Promise<void>((r) => (release = r));
    const fetchBytes = vi.fn(async (id: string) => {
      await gate;
      return png(id);
    });
    const resolver = createAttachmentResolver(fetchBytes, { ...objectUrls().options, now: () => 0 });

    const first = resolver.fetch(["img-1"]);
    expect(resolver.plan([img("img-1")], known).fetch).toEqual([]);
    const second = resolver.fetch(["img-1"]);
    release();
    await Promise.all([first, second]);
    expect(fetchBytes).toHaveBeenCalledTimes(1);
  });

  it("marks an id unavailable on not_found and forbidden, and never asks again", async () => {
    const fetchBytes = vi.fn(async (id: string) => {
      if (id === "gone") throw new ApiError("gone", 404);
      // What a person removed from the hub is answered.
      if (id === "locked") throw new ApiError("locked", 403);
      return png(id);
    });
    const resolver = createAttachmentResolver(fetchBytes, { ...objectUrls().options, now: () => 0 });
    const resolved = await resolver.fetch(["gone", "locked", "img-1"]);
    expect([...resolved.keys()]).toEqual(["img-1"]);
    const plan = resolver.plan(
      [img("gone"), link("locked"), img("img-1")],
      new Set(["gone", "locked", "img-1"])
    );
    expect(plan.unavailable).toEqual([
      { id: "gone", kind: "image" },
      { id: "locked", kind: "link" },
    ]);
    expect(plan.fetch).toEqual([]);
  });

  it("shows an image reference to an attachment that is not an image as unavailable, and its file link as usual", async () => {
    const urls = objectUrls();
    const fetchBytes = vi.fn(async () => new Blob(["%PDF"], { type: "application/pdf" }));
    const resolver = createAttachmentResolver(fetchBytes, { ...urls.options, now: () => 0 });

    const resolved = await resolver.fetch(["doc-1"]);
    const plan = resolver.plan([img("doc-1"), link("doc-1")], known);

    expect(resolved.size).toBe(0);
    expect(plan).toEqual({ setSrc: [], fetch: [], unavailable: [{ id: "doc-1", kind: "image" }] });
    expect(fetchBytes).toHaveBeenCalledTimes(1);
    // Nothing a browser would open as a document is ever given a URL.
    expect(urls.made).toEqual([]);
  });

  it.each([401, 408, 429, 502, 0])("retries after a failure that may pass (HTTP %i)", async (status) => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    let now = 0;
    const resolver = createAttachmentResolver(
      async () => {
        throw new ApiError("not now", status);
      },
      { ...objectUrls().options, now: () => now }
    );
    await resolver.fetch(["img-1"]);
    expect(resolver.plan([img("img-1")], known).unavailable).toEqual([]);
    now = 30_000;
    expect(resolver.plan([img("img-1")], known).fetch).toEqual(["img-1"]);
  });

  it("pauses retries for 30 seconds after any other failure", async () => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    let now = 0;
    let fail = true;
    const fetchBytes = vi.fn(async (id: string) => {
      if (fail) throw new ApiError("boom", 500);
      return png(id);
    });
    const resolver = createAttachmentResolver(fetchBytes, { ...objectUrls().options, now: () => now });
    await resolver.fetch(["img-1"]);
    expect(resolver.plan([img("img-1")], known)).toEqual({ setSrc: [], fetch: [], unavailable: [] });
    now = 30_000;
    fail = false;
    expect(resolver.plan([img("img-1")], known).fetch).toEqual(["img-1"]);
    await resolver.fetch(["img-1"]);
    expect(resolver.plan([img("img-1")], known).setSrc).toEqual([{ id: "img-1", url: "blob:test/1" }]);
  });

  it("lets go of every image when disposed, and fetches anew if used again", async () => {
    const urls = objectUrls();
    const resolver = createAttachmentResolver(async (id) => png(id), { ...urls.options, now: () => 0 });
    await resolver.fetch(["img-1", "img-2"]);

    resolver.dispose();

    expect(urls.revoked).toEqual(["blob:test/1", "blob:test/2"]);
    expect(resolver.plan([img("img-1")], known)).toEqual({ setSrc: [], fetch: ["img-1"], unavailable: [] });
  });

  it("keeps no image whose bytes arrive after it was disposed", async () => {
    const urls = objectUrls();
    let release!: () => void;
    const gate = new Promise<void>((r) => (release = r));
    const resolver = createAttachmentResolver(
      async (id) => {
        await gate;
        return png(id);
      },
      { ...urls.options, now: () => 0 }
    );
    const fetching = resolver.fetch(["img-1"]);

    resolver.dispose();
    release();

    expect((await fetching).size).toBe(0);
    expect(urls.made).toEqual([]);
    // Used again, the resolver asks afresh instead of waiting on the request it gave up.
    expect(resolver.plan([img("img-1")], known).fetch).toEqual(["img-1"]);
  });
});
