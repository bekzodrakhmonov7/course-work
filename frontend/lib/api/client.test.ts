import { afterAll, beforeAll, describe, expect, it, vi } from "vitest";
import { createApiClient, parseSseLine } from "./client";
import { ADDRESS_RATE, AI_NOTICE_CHANGED, AI_NOTICE_NOT_ACKNOWLEDGED, ApiError, deactivatedUserIn, describeError, INDEXING_QUEUE, isApiError, QUESTION_LENGTH, QUESTION_RATE } from "./errors";

type FetchMock = ReturnType<typeof vi.fn<typeof fetch>>;

function jsonResponse(body: unknown, init: ResponseInit = {}): Response {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
    ...init,
  });
}

function makeClient(fetchMock: FetchMock, overrides: Partial<Parameters<typeof createApiClient>[0]> = {}) {
  const onUnauthorized = vi.fn();
  const client = createApiClient({
    onUnauthorized,
    baseUrl: "/api",
    streamBaseUrl: "http://backend",
    fetch: fetchMock,
    ...overrides,
  });
  return { client, onUnauthorized };
}

function lastRequest(fetchMock: FetchMock): { url: string; init: RequestInit } {
  const call = fetchMock.mock.calls.at(-1);
  if (!call) throw new Error("fetch was not called");
  return { url: String(call[0]), init: call[1] ?? {} };
}

describe("createApiClient: requests", () => {
  it("sends the session cookie and the JSON content type, and no Authorization header", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({ id: "h1" }));
    const { client } = makeClient(fetchMock);

    await client.hubs.create({ name: "Docs", hub_administrator_id: "u1" });

    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/hubs");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    expect(init.headers).toMatchObject({ "Content-Type": "application/json" });
    expect((init.headers as Record<string, string>).Authorization).toBeUndefined();
    expect(init.body).toBe(JSON.stringify({ name: "Docs", hub_administrator_id: "u1" }));
  });

  it("does not set a JSON content type for FormData uploads", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({ id: "a1" }));
    const { client } = makeClient(fetchMock);

    await client.attachments.upload("h1", "p1", new File(["x"], "x.txt", { type: "text/plain" }));

    const { init } = lastRequest(fetchMock);
    expect(init.body).toBeInstanceOf(FormData);
    expect((init.headers as Record<string, string>)["Content-Type"]).toBeUndefined();
  });

  it("fetches an attachment's bytes with the session, as a blob of the attachment's content type", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(new Response("png bytes", { status: 200, headers: { "Content-Type": "image/png" } }));
    const { client } = makeClient(fetchMock);

    const blob = await client.attachments.download("h1", "p1", "a1");

    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/hubs/h1/pages/p1/attachments/a1/download");
    expect(init.credentials).toBe("include");
    expect(blob.type).toBe("image/png");
    expect(blob.size).toBe("png bytes".length);
  });

  it("lists a page's attachments with the session", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse([]));
    const { client } = makeClient(fetchMock);

    expect(await client.attachments.list("h1", "p1")).toEqual([]);

    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/hubs/h1/pages/p1/attachments");
    expect(init.credentials).toBe("include");
  });

  it("lists an attachment's versions with the session", async () => {
    const versions = [{ version_number: 1, file_size: 3, uploaded_by_name: "Ed", created_at: "", is_current: true }];
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse(versions));
    const { client } = makeClient(fetchMock);

    expect(await client.attachments.versions("h1", "p1", "a1")).toEqual(versions);

    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/hubs/h1/pages/p1/attachments/a1/versions");
    expect(init.credentials).toBe("include");
  });

  it("deletes an attachment with the session", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 204 }));
    const { client } = makeClient(fetchMock);

    await client.attachments.remove("h1", "p1", "a1");

    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/hubs/h1/pages/p1/attachments/a1");
    expect(init.method).toBe("DELETE");
    expect(init.credentials).toBe("include");
  });

  it("fetches the bytes of one attachment version with the session, as a blob", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(new Response("pdf bytes", { status: 200, headers: { "Content-Type": "application/pdf" } }));
    const { client } = makeClient(fetchMock);

    const blob = await client.attachments.downloadVersion("h1", "p1", "a1", 2);

    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/hubs/h1/pages/p1/attachments/a1/versions/2/download");
    expect(init.credentials).toBe("include");
    expect(blob.type).toBe("application/pdf");
  });

  it("tries a failed version of a page and of an attachment again with the session, each on its own path", async () => {
    const queued = { state: "queued", saved_at: "2026-11-19T10:00:00Z", reason: null, delayed: false, next_attempt_at: null };
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async () => Response.json(queued));
    const { client } = makeClient(fetchMock);

    expect(await client.pages.tryAgain("h1", "p1", "v2")).toEqual(queued);
    expect(lastRequest(fetchMock)).toMatchObject({ url: "/api/hubs/h1/pages/p1/versions/v2/try-again", init: { method: "POST" } });
    expect(await client.attachments.tryAgain("h1", "p1", "a1", "av3")).toEqual(queued);
    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/hubs/h1/pages/p1/attachments/a1/versions/av3/try-again");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
  });

  it("reads the hub's needs attention list and takes a version off it with the session", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async () => Response.json([]));
    const { client } = makeClient(fetchMock);

    expect(await client.needsAttention.list("h1")).toEqual([]);
    expect(lastRequest(fetchMock).url).toBe("/api/hubs/h1/needs-attention");
    fetchMock.mockResolvedValue(new Response(null, { status: 204 }));
    await expect(client.needsAttention.takeOff("h1", "v2")).resolves.toBeUndefined();
    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/hubs/h1/needs-attention/v2");
    expect(init.method).toBe("DELETE");
    expect(init.credentials).toBe("include");
  });

  it("reads the hub's gap report with the session", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async () => Response.json([]));
    const { client } = makeClient(fetchMock);

    expect(await client.gapReport.read("h1")).toEqual([]);
    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/hubs/h1/gap-report");
    expect(init.credentials).toBe("include");
  });

  it("reads the hub's question records with the session and only the filters given", async () => {
    const page = { records: [], page: 1, pages: 0, total: 0 };
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async () => jsonResponse(page));
    const { client } = makeClient(fetchMock);

    expect(await client.questionRecords.list("h1")).toEqual(page);
    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/hubs/h1/question-records");
    expect(init.credentials).toBe("include");

    await client.questionRecords.list("h1", { end: "not_found", from: "2026-11-01", to: undefined, page: 2 });
    expect(lastRequest(fetchMock).url).toBe("/api/hubs/h1/question-records?end=not_found&from=2026-11-01&page=2");
  });

  it("exports the hub's question records with the session, as a file named by the server", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(
      async () =>
        new Response("﻿id,asked_on\n", {
          headers: {
            "Content-Type": "text/csv; charset=utf-8",
            "Content-Disposition": 'attachment; filename="question-records-h1.csv"',
          },
        })
    );
    const { client } = makeClient(fetchMock);

    const { blob, filename } = await client.questionRecords.export("h1", "csv");

    expect(filename).toBe("question-records-h1.csv");
    expect(blob.type).toMatch(/^text\/csv/);
    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/hubs/h1/question-records/export?format=csv");
    expect(init.credentials).toBe("include");
  });

  it("approves a held version and rejects one with a note, with the session", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async () => new Response(null, { status: 204 }));
    const { client } = makeClient(fetchMock);

    await expect(client.needsAttention.approve("h1", "v2")).resolves.toBeUndefined();
    expect(lastRequest(fetchMock)).toMatchObject({
      url: "/api/hubs/h1/needs-attention/v2/approve",
      init: { method: "POST", credentials: "include" },
    });
    await expect(client.needsAttention.reject("h1", "v3", "Quote it instead.")).resolves.toBeUndefined();
    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/hubs/h1/needs-attention/v3/reject");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ note: "Quote it instead." });
  });

  it("reads the indexing overview and hurries delayed work with the session", async () => {
    const overview = { hubs: [], delayed_too_long: false, delay_notice_minutes: 15 };
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async () => Response.json(overview));
    const { client } = makeClient(fetchMock);

    expect(await client.indexing.overview()).toEqual(overview);
    expect(lastRequest(fetchMock).url).toBe("/api/admin/indexing");

    fetchMock.mockImplementation(async () => Response.json({ hurried: 2 }));
    expect(await client.indexing.hurry()).toEqual({ hurried: 2 });
    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/admin/indexing/hurry");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
  });

  it("returns undefined for 204 responses", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 204 }));
    const { client } = makeClient(fetchMock);

    await expect(client.pages.remove("h1", "p1")).resolves.toBeUndefined();
    expect(lastRequest(fetchMock).init.method).toBe("DELETE");
  });

  it("lists, resends and revokes invitations with the session, each on its own path", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async (_url, init) =>
      init?.method === "DELETE" ? new Response(null, { status: 204 }) : jsonResponse([])
    );
    const { client } = makeClient(fetchMock);

    await client.invitations.list();
    await client.invitations.resend("i1");
    await client.invitations.revoke("i1");

    expect(fetchMock.mock.calls.map(([url, init]) => [String(url), init?.method ?? "GET"])).toEqual([
      ["/api/invitations", "GET"],
      ["/api/invitations/i1/resend", "POST"],
      ["/api/invitations/i1", "DELETE"],
    ]);
    for (const [, init] of fetchMock.mock.calls) {
      expect(init?.credentials).toBe("include");
    }
  });

  it("asks the server whether there is a session: a 401 from who-am-I is unauthorized and ends the session here", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({ detail: "Not signed in" }, { status: 401 }));
    const { client, onUnauthorized } = makeClient(fetchMock);

    await expect(client.auth.me()).rejects.toMatchObject({ kind: "unauthorized", status: 401 });
    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/auth/me");
    expect(init.credentials).toBe("include");
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it("signs out with the session cookie, and resolves on the empty answer", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 204 }));
    const { client, onUnauthorized } = makeClient(fetchMock);

    await expect(client.auth.signOut()).resolves.toBeUndefined();
    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/auth/sign-out");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    expect(onUnauthorized).not.toHaveBeenCalled();
  });
});

describe("createApiClient: errors", () => {
  it("maps HTTP statuses to kinds and uses the backend detail message", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(jsonResponse({ detail: "Hub is read-only" }, { status: 403 }));
    const { client } = makeClient(fetchMock);

    const err = await client.hubs.get("h1").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 403, kind: "forbidden", message: "Hub is read-only" });
  });

  it("keeps the code and the other fields a refusal carries beside its detail", async () => {
    const user = { id: "u1", email: "gone@example.com", full_name: "Gone Person" };
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse(
        { detail: "A deactivated user has this email address", code: "user_deactivated", user },
        { status: 409 }
      )
    );
    const { client } = makeClient(fetchMock);

    const err = await client.invitations.create({ email: "gone@example.com" }).catch((e) => e);
    expect(err).toMatchObject({
      kind: "conflict",
      message: "A deactivated user has this email address",
      code: "user_deactivated",
    });
    expect(deactivatedUserIn(err)).toEqual(user);
  });

  it("a refusal with only a detail has no code and names no deactivated user", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(jsonResponse({ detail: "A user with this email address already exists" }, { status: 409 }));
    const { client } = makeClient(fetchMock);

    const err = await client.invitations.create({ email: "ann@example.com" }).catch((e) => e);
    expect(err.code).toBeUndefined();
    expect(deactivatedUserIn(err)).toBeNull();
  });

  describe("a refusal by a limit", () => {
    const zone = process.env.TZ;
    beforeAll(() => {
      process.env.TZ = "Europe/Vilnius";
    });
    afterAll(() => {
      process.env.TZ = zone;
    });

    it("says why and until when, the time in the person's own time zone, and keeps the code and the time", async () => {
      const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
        jsonResponse(
          {
            detail: "Too many requests from your network. Try again at 12:05 UTC.",
            code: "address_rate",
            retry_at: "2026-11-22T12:05:00Z",
          },
          { status: 429, headers: { "Content-Type": "application/json", "Retry-After": "42" } }
        )
      );
      const { client } = makeClient(fetchMock);

      const err = await client.hubs.get("h1").catch((e) => e);
      expect(err).toBeInstanceOf(ApiError);
      expect(err).toMatchObject({
        status: 429,
        message: "Too many requests from your network. Try again at 14:05.",
        code: ADDRESS_RATE,
        retryAt: "2026-11-22T12:05:00Z",
      });
    });

    it("by questions per minute takes how many were asked from its field and puts in the time in the person's own time zone", async () => {
      const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
        jsonResponse(
          {
            detail: "A sentence the client does not read numbers from.",
            code: "question_rate",
            retry_at: "2026-11-22T12:05:00Z",
            questions: 30,
          },
          { status: 429, headers: { "Content-Type": "application/json", "Retry-After": "42" } }
        )
      );
      const { client } = makeClient(fetchMock);

      const err = await client.hubs.get("h1").catch((e) => e);
      expect(err).toMatchObject({
        status: 429,
        message: "You have asked 30 questions in the last minute. You can ask again at 14:05.",
        code: QUESTION_RATE,
      });
    });

    it("by the daily quota says the person can ask again tomorrow when the time falls on their next day", async () => {
      vi.useFakeTimers({ toFake: ["Date"] });
      vi.setSystemTime(new Date("2026-11-22T15:00:00Z"));
      try {
        const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
          jsonResponse(
            {
              detail: "You have used today's allowance of the assistant. You can ask again at 00:00 UTC tomorrow.",
              code: "user_daily_tokens",
              retry_at: "2026-11-23T00:00:00Z",
            },
            { status: 429 }
          )
        );
        const { client } = makeClient(fetchMock);

        const err = await client.hubs.get("h1").catch((e) => e);
        expect(err.message).toBe("You have used today's allowance of the assistant. You can ask again at 02:00 tomorrow.");
      } finally {
        vi.useRealTimers();
      }
    });

    it("of a question too long keeps the server's sentence, with no time to try again", async () => {
      const detail = "A question can be at most 2,000 characters long. This one is 2,001.";
      const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
        jsonResponse({ detail, code: "question_length", retry_at: null }, { status: 422 })
      );
      const { client } = makeClient(fetchMock);

      const err = await client.hubs.get("h1").catch((e) => e);
      expect(err).toMatchObject({ status: 422, message: detail, code: QUESTION_LENGTH, retryAt: null });
    });

    it("of a save in a hub with too much waiting to be indexed keeps the server's sentence, with no time to try again", async () => {
      const detail =
        "This hub has 100 versions waiting to be indexed, and may have at most 100. Try again once some have been indexed.";
      const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
        jsonResponse({ detail, code: "indexing_queue", retry_at: null, waiting: 100, most: 100 }, { status: 429 })
      );
      const { client } = makeClient(fetchMock);

      const err = await client.pages.update("h1", "p1", { content: "<p>Tea</p>" }).catch((e) => e);
      expect(err).toMatchObject({ status: 429, message: detail, code: INDEXING_QUEUE, retryAt: null });
    });

    it("of a code the client does not know keeps the server's sentence", async () => {
      const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
        jsonResponse(
          { detail: "Some new limit. Try again at 12:05 UTC.", code: "a_new_limit", retry_at: "2026-11-22T12:05:00Z" },
          { status: 429 }
        )
      );
      const { client } = makeClient(fetchMock);

      const err = await client.hubs.get("h1").catch((e) => e);
      expect(err.message).toBe("Some new limit. Try again at 12:05 UTC.");
    });
  });

  it("falls back to a status message when the error body is not JSON", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response("<html>", { status: 404 }));
    const { client } = makeClient(fetchMock);

    const err = await client.pages.get("h1", "p1").catch((e) => e);
    expect(err).toMatchObject({ kind: "not_found", message: "Not found" });
    expect(isApiError(err, "not_found")).toBe(true);
  });

  it("joins pydantic validation details", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse({ detail: [{ msg: "title required" }, { msg: "content too long" }] }, { status: 422 })
    );
    const { client } = makeClient(fetchMock);

    const err = await client.pages.create("h1", { title: "" }).catch((e) => e);
    expect(err).toMatchObject({ kind: "validation", message: "title required; content too long" });
  });

  it("keeps the code and the requirement a refusal names", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse(
        { detail: "The password is on the list of unsafe passwords", code: "password_refused", requirement: "unsafe" },
        { status: 422 }
      )
    );
    const { client } = makeClient(fetchMock);

    const err = await client.auth
      .changePassword({ current_password: "the-old-password", new_password: "QwertyUiop123" })
      .catch((e) => e);
    expect(err).toMatchObject({
      kind: "validation",
      message: "The password is on the list of unsafe passwords",
      code: "password_refused",
      requirement: "unsafe",
    });
  });

  it("leaves the code and the requirement undefined when the refusal names none", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({ detail: "Nope" }, { status: 400 }));
    const { client } = makeClient(fetchMock);

    const err = await client.hubs.get("h1").catch((e) => e);
    expect(err.code).toBeUndefined();
    expect(err.requirement).toBeUndefined();
  });

  it("does not end the session when the current password is wrong", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      jsonResponse({ detail: "The current password is not correct", code: "wrong_current_password" }, { status: 400 })
    );
    const { client, onUnauthorized } = makeClient(fetchMock);

    const err = await client.auth
      .changePassword({ current_password: "wrong", new_password: "copper-window-harvest" })
      .catch((e) => e);
    expect(err).toMatchObject({ status: 400, code: "wrong_current_password" });
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it("changes the password with the session and names no user", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 204 }));
    const { client } = makeClient(fetchMock);

    await client.auth.changePassword({ current_password: "the-old-password", new_password: "copper-window-harvest" });

    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/auth/password");
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    expect(JSON.parse(init.body as string)).toEqual({
      current_password: "the-old-password",
      new_password: "copper-window-harvest",
    });
  });

  it("turns a network failure into a status-0 network ApiError", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockRejectedValue(new TypeError("Failed to fetch"));
    const { client } = makeClient(fetchMock);

    const err = await client.hubs.list().catch((e) => e);
    expect(err).toMatchObject({ status: 0, kind: "network" });
    expect(describeError(err, "fallback")).toMatch(/Unable to connect/);
  });

  it("calls onUnauthorized for a 401 on a session request and still rejects", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({ detail: "expired" }, { status: 401 }));
    const { client, onUnauthorized } = makeClient(fetchMock);

    await expect(client.users.list()).rejects.toMatchObject({ kind: "unauthorized" });
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });

  it("does not call onUnauthorized when sign-in itself is rejected", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(jsonResponse({ detail: "Incorrect email or password" }, { status: 401 }));
    const { client, onUnauthorized } = makeClient(fetchMock);

    await expect(client.auth.signIn({ email: "a@b.c", password: "nope" })).rejects.toMatchObject({
      kind: "unauthorized",
      message: "Incorrect email or password",
    });
    expect(onUnauthorized).not.toHaveBeenCalled();
    const { init } = lastRequest(fetchMock);
    expect((init.headers as Record<string, string>).Authorization).toBeUndefined();
  });
});

describe("createApiClient: auth", () => {
  it("signIn sends the credentials, whose answer sets the session cookie, then loads the user with that cookie", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({ set_up_due: false, recovery_codes_left: null, remembered_browser_token: null }))
      .mockResolvedValueOnce(jsonResponse({ id: "u1", email: "a@b.c", role: "user" }));
    const { client } = makeClient(fetchMock);

    const result = await client.auth.signIn({ email: "a@b.c", password: "secret" });

    expect(result).not.toHaveProperty("token");
    expect(result.user).toMatchObject({ id: "u1" });
    const [tokenCall, meCall] = fetchMock.mock.calls;
    expect(String(tokenCall[0])).toBe("/api/auth/token");
    expect(tokenCall[1]?.headers).toMatchObject({ "Content-Type": "application/x-www-form-urlencoded" });
    expect(String(tokenCall[1]?.body)).toBe("username=a%40b.c&password=secret");
    expect(tokenCall[1]?.credentials).toBe("include");
    expect(String(meCall[0])).toBe("/api/auth/me");
    expect(meCall[1]?.credentials).toBe("include");
    expect((meCall[1]?.headers as Record<string, string>).Authorization).toBeUndefined();
  });

  it("signIn sends the code from the authenticator together with the address and the password", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({ set_up_due: false }))
      .mockResolvedValueOnce(jsonResponse({ id: "u1", email: "a@b.c", role: "user" }));
    const { client } = makeClient(fetchMock);

    await client.auth.signIn({ email: "a@b.c", password: "secret", code: "123456" });

    expect(String(fetchMock.mock.calls[0][1]?.body)).toBe("username=a%40b.c&password=secret&code=123456");
  });

  it("signIn that needs a code is refused with the code 'code_needed' and ends no session", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(
        jsonResponse({ detail: "Enter the code from your authenticator.", code: "code_needed" }, { status: 401 })
      );
    const { client, onUnauthorized } = makeClient(fetchMock);

    await expect(client.auth.signIn({ email: "a@b.c", password: "secret" })).rejects.toMatchObject({ status: 401, code: "code_needed" });
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it("in a set-up session begins set-up without a password, and completing gives the recovery codes alone", async () => {
    const setUp = { secret: "JBSWY3DP", otpauth_uri: "otpauth://totp/Wiki:a%40b.c?secret=JBSWY3DP&issuer=Wiki" };
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse(setUp))
      .mockResolvedValueOnce(jsonResponse({ recovery_codes: ["AAAA-BBBB-CCCC-DDDD"] }));
    const { client } = makeClient(fetchMock);

    expect(await client.auth.beginAuthenticatorSetUp()).toEqual(setUp);
    expect(await client.auth.completeAuthenticatorSetUp("123456")).toEqual({
      recoveryCodes: ["AAAA-BBBB-CCCC-DDDD"],
    });

    const [begin, complete] = fetchMock.mock.calls;
    expect(JSON.parse(begin[1]?.body as string)).toEqual({});
    expect(String(complete[0])).toBe("/api/auth/authenticator/confirm");
    expect(JSON.parse(complete[1]?.body as string)).toEqual({ code: "123456" });
    expect(complete[1]?.credentials).toBe("include");
  });

  it("a refusal of a set-up session keeps its code and ends no session", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(jsonResponse({ detail: "Set up an authenticator to go on.", code: "set_up_due" }, { status: 403 }));
    const { client, onUnauthorized } = makeClient(fetchMock);

    await expect(client.hubs.list()).rejects.toMatchObject({ status: 403, code: "set_up_due" });
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it("reads and changes the two-step sign-in settings", async () => {
    const settings = { requirement: "required", remembered_browser_days: 7 };
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async () => jsonResponse(settings));
    const { client } = makeClient(fetchMock);

    expect(await client.twoStepSignIn.settings()).toEqual(settings);
    expect(lastRequest(fetchMock)).toMatchObject({ url: "/api/admin/two-step-sign-in", init: { method: "GET" } });

    expect(await client.twoStepSignIn.changeSettings({ requirement: "required" })).toEqual(settings);
    const { url, init } = lastRequest(fetchMock);
    expect([url, init.method]).toEqual(["/api/admin/two-step-sign-in", "PUT"]);
    expect(JSON.parse(init.body as string)).toEqual({ requirement: "required" });

    // Remembering is switched off with null, which is sent and not left out.
    await client.twoStepSignIn.changeSettings({ remembered_browser_days: null });
    expect(JSON.parse(lastRequest(fetchMock).init.body as string)).toEqual({ remembered_browser_days: null });
  });

  it("reads and sets the period of restoring", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async () => jsonResponse({ restorable_days: 90 }));
    const { client } = makeClient(fetchMock);

    expect(await client.periodOfRestoring.get()).toEqual({ restorable_days: 90 });
    expect(lastRequest(fetchMock)).toMatchObject({ url: "/api/admin/period-of-restoring", init: { method: "GET" } });

    expect(await client.periodOfRestoring.set(90)).toEqual({ restorable_days: 90 });
    const { url, init } = lastRequest(fetchMock);
    expect([url, init.method]).toEqual(["/api/admin/period-of-restoring", "PUT"]);
    expect(JSON.parse(init.body as string)).toEqual({ restorable_days: 90 });
  });

  it("reads and sets for how many days a question record is kept", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async () => jsonResponse({ kept_days: 90 }));
    const { client } = makeClient(fetchMock);

    expect(await client.questionRecordsPeriod.get()).toEqual({ kept_days: 90 });
    expect(lastRequest(fetchMock)).toMatchObject({ url: "/api/admin/question-records-period", init: { method: "GET" } });

    expect(await client.questionRecordsPeriod.set(90)).toEqual({ kept_days: 90 });
    const { url, init } = lastRequest(fetchMock);
    expect([url, init.method]).toEqual(["/api/admin/question-records-period", "PUT"]);
    expect(JSON.parse(init.body as string)).toEqual({ kept_days: 90 });
  });

  it("reads and sets how long an invitation link and a reset link work", async () => {
    const lifetimes = { invitation_hours: 24, reset_link_hours: 2 };
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async () => jsonResponse(lifetimes));
    const { client } = makeClient(fetchMock);

    expect(await client.linkLifetimes.get()).toEqual(lifetimes);
    expect(lastRequest(fetchMock)).toMatchObject({ url: "/api/admin/link-lifetimes", init: { method: "GET" } });

    expect(await client.linkLifetimes.set(lifetimes)).toEqual(lifetimes);
    const { url, init } = lastRequest(fetchMock);
    expect([url, init.method]).toEqual(["/api/admin/link-lifetimes", "PUT"]);
    expect(JSON.parse(init.body as string)).toEqual(lifetimes);
  });

  it("reads the security events with only the filters given", async () => {
    const page = { events: [], page: 2, pages: 2, total: 51 };
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async () => jsonResponse(page));
    const { client } = makeClient(fetchMock);

    expect(await client.securityEvents.list()).toEqual(page);
    expect(lastRequest(fetchMock)).toMatchObject({ url: "/api/admin/security-events", init: { method: "GET" } });

    await client.securityEvents.list({ type: "provider_switched_off", outcome: undefined, hub_id: "h1", page: 2 });
    expect(lastRequest(fetchMock).url).toBe("/api/admin/security-events?type=provider_switched_off&hub_id=h1&page=2");
  });

  it("reads the usage with only the period given", async () => {
    const usage = { hubs: [], people: [] };
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async () => jsonResponse(usage));
    const { client } = makeClient(fetchMock);

    expect(await client.usage.read()).toEqual(usage);
    expect(lastRequest(fetchMock)).toMatchObject({ url: "/api/admin/usage", init: { method: "GET" } });

    await client.usage.read({ from: "2026-11-01T00:00:00.000Z", to: undefined });
    expect(lastRequest(fetchMock).url).toBe("/api/admin/usage?from=2026-11-01T00%3A00%3A00.000Z");
  });

  it("reads the AI notice and acknowledges it, and tells a question refused for want of an acknowledgment by its code", async () => {
    const notice = { version: 1, kept_days: 30, title: "Before you ask", points: ["One."], acknowledged: false };
    const fetchMock = vi.fn<typeof fetch>().mockImplementation(async () => jsonResponse(notice));
    const { client } = makeClient(fetchMock);

    expect(await client.aiNotice.read()).toEqual(notice);
    expect(lastRequest(fetchMock)).toMatchObject({ url: "/api/ai-notice", init: { method: "GET" } });

    fetchMock.mockImplementation(async () =>
      jsonResponse({ acknowledged_at: "2026-11-21T10:00:00Z", version: 1, kept_days: 30 }, { status: 201 })
    );
    expect(await client.aiNotice.acknowledge(notice)).toEqual({ acknowledged_at: "2026-11-21T10:00:00Z", version: 1, kept_days: 30 });
    const acknowledged = lastRequest(fetchMock);
    expect([acknowledged.url, acknowledged.init.method]).toEqual(["/api/ai-notice/acknowledgments", "POST"]);
    expect(JSON.parse(acknowledged.init.body as string)).toEqual({ version: 1, kept_days: 30 });

    fetchMock.mockImplementation(async () =>
      jsonResponse({ detail: "The AI notice has changed.", code: "ai_notice_changed" }, { status: 409 })
    );
    await expect(client.aiNotice.acknowledge(notice)).rejects.toMatchObject({ status: 409, code: AI_NOTICE_CHANGED });

    fetchMock.mockImplementation(async () =>
      jsonResponse({ detail: "Read the AI notice first.", code: "ai_notice_not_acknowledged" }, { status: 403 })
    );
    const refused = client.chat.sendMessage("s1", { content: "Hi?" })[Symbol.asyncIterator]().next();
    await expect(refused).rejects.toMatchObject({ status: 403, code: AI_NOTICE_NOT_ACKNOWLEDGED });
  });

  it("signIn that needs a code says for how many days a browser is remembered, or null while remembering is off", async () => {
    const codeNeeded = (remembered_browser_days: number | null) =>
      jsonResponse(
        { detail: "Enter the code from your authenticator.", code: "code_needed", remembered_browser_days },
        { status: 401 }
      );
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(codeNeeded(14)).mockResolvedValueOnce(codeNeeded(null));
    const { client } = makeClient(fetchMock);

    await expect(client.auth.signIn({ email: "a@b.c", password: "secret" })).rejects.toMatchObject({ rememberedBrowserDays: 14 });
    await expect(client.auth.signIn({ email: "a@b.c", password: "secret" })).rejects.toMatchObject({ rememberedBrowserDays: null });
  });

  it("begins and completes the set-up of an authenticator with the session", async () => {
    const setUp = { secret: "JBSWY3DP", otpauth_uri: "otpauth://totp/Wiki:a%40b.c?secret=JBSWY3DP&issuer=Wiki" };
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse(setUp))
      .mockResolvedValueOnce(jsonResponse({ recovery_codes: ["AAAA-BBBB-CCCC-DDDD", "EEEE-FFFF-GGGG-HHHH"] }));
    const { client } = makeClient(fetchMock);

    expect(await client.auth.beginAuthenticatorSetUp("the-password")).toEqual(setUp);
    // Completing answers with the recovery codes.
    expect(await client.auth.completeAuthenticatorSetUp("123456")).toEqual({
      recoveryCodes: ["AAAA-BBBB-CCCC-DDDD", "EEEE-FFFF-GGGG-HHHH"],
    });

    const [begin, complete] = fetchMock.mock.calls;
    expect(String(begin[0])).toBe("/api/auth/authenticator/set-up");
    expect(JSON.parse(begin[1]?.body as string)).toEqual({ password: "the-password" });
    expect(String(complete[0])).toBe("/api/auth/authenticator/confirm");
    expect(JSON.parse(complete[1]?.body as string)).toEqual({ code: "123456" });
    for (const [, init] of [begin, complete]) {
      expect(init?.method).toBe("POST");
      expect(init?.credentials).toBe("include");
    }
  });

  it("signIn says how many recovery codes are left when the server says so, and otherwise nothing", async () => {
    const user = { id: "u1", email: "a@b.c", role: "user" };
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({ set_up_due: false, recovery_codes_left: 0 }))
      .mockResolvedValueOnce(jsonResponse(user))
      .mockResolvedValueOnce(jsonResponse({ set_up_due: false, recovery_codes_left: null }))
      .mockResolvedValueOnce(jsonResponse(user));
    const { client } = makeClient(fetchMock);

    expect((await client.auth.signIn({ email: "a@b.c", password: "secret", code: "AAAA-BBBB-CCCC-DDDD" })).recoveryCodesLeft).toBe(0);
    expect((await client.auth.signIn({ email: "a@b.c", password: "secret", code: "123456" })).recoveryCodesLeft).toBeUndefined();
  });

  it("asks for a new set of recovery codes with the password, a code and the session's token", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(jsonResponse({ recovery_codes: ["AAAA-BBBB-CCCC-DDDD"] }));
    const { client } = makeClient(fetchMock);

    expect(await client.auth.newRecoveryCodes({ password: "the-password", code: "123456" })).toEqual(["AAAA-BBBB-CCCC-DDDD"]);

    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("/api/auth/authenticator/recovery-codes");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(init?.body as string)).toEqual({ password: "the-password", code: "123456" });
    expect(init?.credentials).toBe("include");
  });

  it("begins a move of the authenticator and turns it off with the password, a code and the session's token", async () => {
    const setUp = { secret: "JBSWY3DP", otpauth_uri: "otpauth://totp/Wiki:a%40b.c?secret=JBSWY3DP&issuer=Wiki" };
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse(setUp))
      .mockResolvedValueOnce(new Response(null, { status: 204 }));
    const { client } = makeClient(fetchMock);

    expect(await client.auth.beginAuthenticatorMove({ password: "the-password", code: "123456" })).toEqual(setUp);
    expect(await client.auth.turnOffAuthenticator({ password: "the-password", code: "654321" })).toBeUndefined();

    const [move, turnOff] = fetchMock.mock.calls;
    expect(String(move[0])).toBe("/api/auth/authenticator/move");
    expect(JSON.parse(move[1]?.body as string)).toEqual({ password: "the-password", code: "123456" });
    expect(String(turnOff[0])).toBe("/api/auth/authenticator/turn-off");
    expect(JSON.parse(turnOff[1]?.body as string)).toEqual({ password: "the-password", code: "654321" });
    for (const [, init] of [move, turnOff]) {
      expect(init?.method).toBe("POST");
      expect(init?.credentials).toBe("include");
    }
  });

  it("resets another user's authenticator with the session and no body", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(new Response(null, { status: 204 }));
    const { client } = makeClient(fetchMock);

    expect(await client.users.resetAuthenticator("u2")).toBeUndefined();

    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("/api/users/u2/authenticator/reset");
    expect(init?.method).toBe("POST");
    expect(init?.body).toBeUndefined();
    expect(init?.credentials).toBe("include");
  });

  it("signIn asks to remember the browser and sends the browser's token, and returns the token the server gives", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(
        jsonResponse({ set_up_due: false, remembered_browser_token: "new-browser" })
      )
      .mockResolvedValueOnce(jsonResponse({ id: "u1", email: "a@b.c", role: "user" }))
      .mockResolvedValueOnce(
        jsonResponse({ set_up_due: false, remembered_browser_token: null })
      )
      .mockResolvedValueOnce(jsonResponse({ id: "u1", email: "a@b.c", role: "user" }));
    const { client } = makeClient(fetchMock);

    const remembered = await client.auth.signIn({ email: "a@b.c", password: "secret", code: "123456", remember_browser: true });
    const later = await client.auth.signIn({ email: "a@b.c", password: "secret", remembered_browser_token: "new-browser" });

    expect(String(fetchMock.mock.calls[0][1]?.body)).toBe(
      "username=a%40b.c&password=secret&code=123456&remember_browser=true"
    );
    expect(remembered.rememberedBrowserToken).toBe("new-browser");
    expect(String(fetchMock.mock.calls[2][1]?.body)).toBe(
      "username=a%40b.c&password=secret&remembered_browser_token=new-browser"
    );
    expect(later.rememberedBrowserToken).toBeUndefined();
  });

  it("forgets the signed-in user's remembered browsers with the session and nothing else", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(new Response(null, { status: 204 }));
    const { client } = makeClient(fetchMock);

    expect(await client.auth.forgetRememberedBrowsers()).toBeUndefined();

    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("/api/auth/remembered-browsers");
    expect(init?.method).toBe("DELETE");
    expect(init?.body).toBeUndefined();
    expect(init?.credentials).toBe("include");
  });

  it("accepting an invitation, whose answer sets the session cookie, then loads the new user with that cookie", async () => {
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValueOnce(jsonResponse({ set_up_due: false }))
      .mockResolvedValueOnce(jsonResponse({ id: "u2", email: "nina@example.com", role: "user" }));
    const { client } = makeClient(fetchMock);
    const payload = { token: "link-token", full_name: "Nina Novak", password: "a-long-enough-password" };

    const result = await client.invitations.accept(payload);

    expect(result).toEqual({ user: { id: "u2", email: "nina@example.com", role: "user" } });
    const [acceptCall, meCall] = fetchMock.mock.calls;
    expect(String(acceptCall[0])).toBe("/api/invitations/accept");
    expect(acceptCall[1]?.method).toBe("POST");
    expect(acceptCall[1]?.body).toBe(JSON.stringify(payload));
    expect(acceptCall[1]?.credentials).toBe("include");
    expect(String(meCall[0])).toBe("/api/auth/me");
    expect(meCall[1]?.credentials).toBe("include");
  });

  it("an invitation link that is no longer valid is the kind 'gone', with the backend's sentence", async () => {
    const detail = "This invitation is no longer valid. Ask a system administrator for a new one";
    const fetchMock = vi
      .fn<typeof fetch>()
      .mockResolvedValue(jsonResponse({ detail, code: "invitation_not_valid" }, { status: 410 }));
    const { client, onUnauthorized } = makeClient(fetchMock);

    const err = await client.invitations.accept({ token: "t", full_name: "N", password: "p" }).catch((e) => e);

    expect(err).toMatchObject({ status: 410, kind: "gone", message: detail });
    expect(onUnauthorized).not.toHaveBeenCalled();
  });

  it("asking for a reset link sends the address, and resolves on the empty answer", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 204 }));
    const { client } = makeClient(fetchMock);

    await expect(client.auth.requestPasswordReset("nina@example.com")).resolves.toBeUndefined();

    const [call] = fetchMock.mock.calls;
    expect(String(call[0])).toBe("/api/auth/password-reset");
    expect(call[1]?.method).toBe("POST");
    expect(call[1]?.body).toBe(JSON.stringify({ email: "nina@example.com" }));
    expect((call[1]?.headers as Record<string, string>).Authorization).toBeUndefined();
  });

  it("asking for an unlock link sends the address as typed, and resolves on the empty answer", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 204 }));
    const { client } = makeClient(fetchMock);

    await expect(client.auth.requestUnlockLink("Nina@example.com")).resolves.toBeUndefined();

    const [call] = fetchMock.mock.calls;
    expect(String(call[0])).toBe("/api/auth/unlock-link");
    expect(call[1]?.method).toBe("POST");
    expect(call[1]?.body).toBe(JSON.stringify({ email: "Nina@example.com" }));
    expect((call[1]?.headers as Record<string, string>).Authorization).toBeUndefined();
  });

  it("using an unlock link sends its token, and resolves on the empty answer", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 204 }));
    const { client } = makeClient(fetchMock);

    await expect(client.auth.unlock("link-token")).resolves.toBeUndefined();

    const [call] = fetchMock.mock.calls;
    expect(String(call[0])).toBe("/api/auth/unlock");
    expect(call[1]?.method).toBe("POST");
    expect(call[1]?.body).toBe(JSON.stringify({ token: "link-token" }));
    expect((call[1]?.headers as Record<string, string>).Authorization).toBeUndefined();
  });

  it("using a reset link loads no user", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValueOnce(new Response(null, { status: 204 }));
    const { client } = makeClient(fetchMock);
    const payload = { token: "link-token", password: "a-long-enough-password" };

    await expect(client.auth.resetPassword(payload)).resolves.toBeUndefined();

    // One call: no user is loaded, as the link gives no session.
    const [resetCall] = fetchMock.mock.calls;
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(String(resetCall[0])).toBe("/api/auth/password-reset/confirm");
    expect(resetCall[1]?.body).toBe(JSON.stringify(payload));
    expect((resetCall[1]?.headers as Record<string, string>).Authorization).toBeUndefined();
  });
});

describe("createApiClient: renaming a chat session", () => {
  it("sends the new title to the session and returns the session as renamed", async () => {
    const renamed = { id: "s1", title: "Holiday rules" };
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse(renamed));
    const { client } = makeClient(fetchMock);

    expect(await client.chat.renameSession("s1", "Holiday rules")).toEqual(renamed);

    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/chat/sessions/s1");
    expect(init.method).toBe("PATCH");
    expect(JSON.parse(String(init.body))).toEqual({ title: "Holiday rules" });
  });
});

describe("createApiClient: chat streaming", () => {
  function sseResponse(chunks: string[]): Response {
    const encoder = new TextEncoder();
    const stream = new ReadableStream<Uint8Array>({
      start(controller) {
        for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
        controller.close();
      },
    });
    return new Response(stream, { status: 200, headers: { "Content-Type": "text/event-stream" } });
  }

  it("uses the stream base URL and yields events until done", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(
      sseResponse([
        'data: {"type":"sentence","content":"Hello.","quote_numbers":[1],"quotes":[]}\n',
        'data: {"type":"sen', // split mid-line across chunks
        'tence","content":"Bye.","quote_numbers":[2],"quotes":[]}\n\nnot-data\n',
        'data: {"type":"done"}\n',
        'data: {"type":"not_found","content":"ignored after done"}\n',
      ])
    );
    const { client } = makeClient(fetchMock);

    const events = [];
    for await (const event of client.chat.sendMessage("s1", { content: "hi" })) events.push(event);

    expect(events).toEqual([
      { type: "sentence", content: "Hello.", quote_numbers: [1], quotes: [] },
      { type: "sentence", content: "Bye.", quote_numbers: [2], quotes: [] },
      { type: "done" },
    ]);
    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("http://backend/chat/sessions/s1/messages");
    expect(init.headers).toMatchObject({ Accept: "text/event-stream" });
    // The stream base URL is another origin: the session cookie goes along all the same.
    expect(init.credentials).toBe("include");
  });

  it("rejects before yielding when the stream request fails", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({ detail: "no such session" }, { status: 404 }));
    const { client } = makeClient(fetchMock);

    const iterate = async () => {
      for await (const _ of client.chat.sendMessage("missing", { content: "hi" })) void _;
    };
    await expect(iterate()).rejects.toMatchObject({ kind: "not_found", message: "no such session" });
  });
});

describe("parseSseLine", () => {
  it("parses data lines and ignores everything else", () => {
    expect(parseSseLine('data: {"type":"done"}')).toEqual({ type: "done" });
    expect(parseSseLine("data: ")).toBeNull();
    expect(parseSseLine("event: ping")).toBeNull();
    expect(parseSseLine("data: {not json")).toBeNull();
  });
});
