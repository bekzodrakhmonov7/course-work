import { afterEach, describe, expect, it, vi } from "vitest";
import { apiAddress, apiProxyRules } from "./address";
import { createApiClient } from "./client";
import { apiOriginOutside, contentSecurityPolicy } from "../security-headers";

/** The addresses a client built with this address of the API asks, for an ordinary and for a streamed request. */
async function addressesAsked(configured: string): Promise<{ ordinary: string; streamed: string }> {
  const fetchMock = vi.fn<typeof fetch>().mockImplementation(async () => new Response("[]", { status: 200 }));
  const client = createApiClient({ fetch: fetchMock, streamBaseUrl: apiAddress(configured) });

  await client.hubs.list();
  const ordinary = String(fetchMock.mock.calls.at(-1)?.[0]);
  for await (const _ of client.chat.sendMessage("s1", { content: "How do I request leave?" })) void _;
  const streamed = String(fetchMock.mock.calls.at(-1)?.[0]);
  return { ordinary, streamed };
}

afterEach(() => {
  vi.unstubAllEnvs();
});

describe("a web client built with the API at the relative /api (one address)", () => {
  it("sends ordinary and streamed requests under /api of the page's own origin", async () => {
    const { ordinary, streamed } = await addressesAsked("/api");

    expect(ordinary).toBe("/api/hubs");
    expect(streamed).toBe("/api/chat/sessions/s1/messages");
  });

  it("reads the address the same with a slash at its end", async () => {
    expect(apiAddress("/api/")).toBe("/api");
    expect((await addressesAsked("/api/")).streamed).toBe("/api/chat/sessions/s1/messages");
  });

  it("passes nothing on to the API itself: what is under /api never reaches it, so no rule can loop", () => {
    expect(apiProxyRules(apiAddress("/api"))).toEqual([]);
  });

  it("is sent pages whose content security policy names no origin beside their own", () => {
    const policy = contentSecurityPolicy({
      nonce: "abc123",
      dev: false,
      apiOrigin: apiOriginOutside(apiAddress("/api"), "https://wiki.example"),
    });

    expect(policy).not.toMatch(/https?:|wss?:|wiki\.example|localhost/);
    expect(policy).toContain("connect-src 'self';");
  });
});

describe("a web client given an absolute address of the API, as in development", () => {
  it("streams answers straight from the API and sends ordinary requests through its own /api", async () => {
    const { ordinary, streamed } = await addressesAsked("http://localhost:8000");

    expect(ordinary).toBe("/api/hubs");
    expect(streamed).toBe("http://localhost:8000/chat/sessions/s1/messages");
  });

  it("passes what is under /api on to the API, with the prefix removed", () => {
    expect(apiProxyRules(apiAddress("http://localhost:8000"))).toEqual([
      { source: "/api/:path*", destination: "http://localhost:8000/:path*" },
    ]);
  });

  it("takes the API to be on port 8000 of the same machine when the build was given no address", async () => {
    vi.stubEnv("NEXT_PUBLIC_API_URL", "");
    vi.resetModules();

    expect((await import("./address")).builtApiAddress).toBe("http://localhost:8000");
  });

  it("uses the address the build was given", async () => {
    vi.stubEnv("NEXT_PUBLIC_API_URL", "/api");
    vi.resetModules();

    expect((await import("./address")).builtApiAddress).toBe("/api");
  });

  it("is sent pages whose content security policy names the API's origin and no other", () => {
    const policy = contentSecurityPolicy({
      nonce: "abc123",
      dev: false,
      apiOrigin: apiOriginOutside(apiAddress("http://localhost:8000"), "http://localhost:3000"),
    });

    expect(policy).toContain("connect-src 'self' http://localhost:8000;");
  });
});
