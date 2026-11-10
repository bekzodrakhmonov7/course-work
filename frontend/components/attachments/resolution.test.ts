import { describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api";
import {
  createAttachmentResolver,
  createResolutionCache,
  planResolution,
  type FoundRef,
} from "./resolution";

const known = new Set(["img-1", "img-2", "doc-1"]);
const img = (id: string): FoundRef => ({ id, kind: "image" });
const link = (id: string): FoundRef => ({ id, kind: "link" });

describe("planResolution", () => {
  it("fetches a signed link for an image it has never seen", () => {
    const plan = planResolution([img("img-1")], known, createResolutionCache(), 1_000);
    expect(plan).toEqual({ setSrc: [], fetch: ["img-1"], unavailable: [] });
  });

  it("asks for each image id once even when it appears several times", () => {
    const plan = planResolution([img("img-1"), img("img-1")], known, createResolutionCache(), 0);
    expect(plan.fetch).toEqual(["img-1"]);
  });

  it("uses a cached signed link while it is fresh", () => {
    const cache = createResolutionCache();
    cache.links.set("img-1", { url: "blob:one", freshUntil: 5_000 });
    const plan = planResolution([img("img-1")], known, cache, 4_999);
    expect(plan).toEqual({ setSrc: [{ id: "img-1", url: "blob:one" }], fetch: [], unavailable: [] });
  });

  it("refetches once the cached signed link is no longer fresh", () => {
    const cache = createResolutionCache();
    cache.links.set("img-1", { url: "blob:one", freshUntil: 5_000 });
    const plan = planResolution([img("img-1")], known, cache, 5_000);
    expect(plan.setSrc).toEqual([]);
    expect(plan.fetch).toEqual(["img-1"]);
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

  it("leaves known file links alone: they need no signed link until clicked", () => {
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
  it("stores fetched signed links and keeps them fresh for 80% of expires_in", async () => {
    let now = 0;
    const fetchSignedUrl = vi.fn(async (id: string) => ({ url: `blob:${id}`, expires_in: 100 }));
    const resolver = createAttachmentResolver(fetchSignedUrl, { now: () => now });

    const resolved = await resolver.fetch(["img-1"]);
    expect(resolved).toEqual(new Map([["img-1", "blob:img-1"]]));
    expect(fetchSignedUrl).toHaveBeenCalledWith("img-1");

    now = 79_999;
    expect(resolver.plan([img("img-1")], known).setSrc).toEqual([{ id: "img-1", url: "blob:img-1" }]);
    now = 80_000;
    expect(resolver.plan([img("img-1")], known).fetch).toEqual(["img-1"]);
  });

  it("falls back to ten minutes when the response carries no expires_in", async () => {
    let now = 0;
    const resolver = createAttachmentResolver(async (id) => ({ url: `blob:${id}` }), { now: () => now });
    await resolver.fetch(["img-1"]);
    now = 10 * 60 * 1000 - 1;
    expect(resolver.plan([img("img-1")], known).setSrc).toHaveLength(1);
    now = 10 * 60 * 1000;
    expect(resolver.plan([img("img-1")], known).fetch).toEqual(["img-1"]);
  });

  it("dedupes requests for an id that is already in flight", async () => {
    let release!: () => void;
    const gate = new Promise<void>((r) => (release = r));
    const fetchSignedUrl = vi.fn(async (id: string) => {
      await gate;
      return { url: `blob:${id}`, expires_in: 900 };
    });
    const resolver = createAttachmentResolver(fetchSignedUrl, { now: () => 0 });

    const first = resolver.fetch(["img-1"]);
    expect(resolver.plan([img("img-1")], known).fetch).toEqual([]);
    const second = resolver.fetch(["img-1"]);
    release();
    await Promise.all([first, second]);
    expect(fetchSignedUrl).toHaveBeenCalledTimes(1);
  });

  it("marks an id unavailable on not_found and forbidden, and never asks again", async () => {
    const fetchSignedUrl = vi.fn(async (id: string) => {
      if (id === "gone") throw new ApiError("gone", 404);
      if (id === "locked") throw new ApiError("locked", 403);
      return { url: `blob:${id}`, expires_in: 900 };
    });
    const resolver = createAttachmentResolver(fetchSignedUrl, { now: () => 0 });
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
    // No signed link is made for anything but an image; the API answers 400.
    const fetchSignedUrl = vi.fn(async () => {
      throw new ApiError("A signed link is made for images only", 400);
    });
    const resolver = createAttachmentResolver(fetchSignedUrl, { now: () => 0 });

    await resolver.fetch(["doc-1"]);
    const plan = resolver.plan([img("doc-1"), link("doc-1")], known);

    expect(plan).toEqual({ setSrc: [], fetch: [], unavailable: [{ id: "doc-1", kind: "image" }] });
    expect(fetchSignedUrl).toHaveBeenCalledTimes(1);
  });

  it.each([401, 408, 429, 502, 0])("retries after a failure that may pass (HTTP %i)", async (status) => {
    vi.spyOn(console, "error").mockImplementation(() => {});
    let now = 0;
    const resolver = createAttachmentResolver(
      async () => {
        throw new ApiError("not now", status);
      },
      { now: () => now }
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
    const fetchSignedUrl = vi.fn(async (id: string) => {
      if (fail) throw new ApiError("boom", 500);
      return { url: `blob:${id}`, expires_in: 900 };
    });
    const resolver = createAttachmentResolver(fetchSignedUrl, { now: () => now });
    await resolver.fetch(["img-1"]);
    expect(resolver.plan([img("img-1")], known)).toEqual({ setSrc: [], fetch: [], unavailable: [] });
    now = 30_000;
    fail = false;
    expect(resolver.plan([img("img-1")], known).fetch).toEqual(["img-1"]);
    await resolver.fetch(["img-1"]);
    expect(resolver.plan([img("img-1")], known).setSrc).toEqual([{ id: "img-1", url: "blob:img-1" }]);
  });
});
