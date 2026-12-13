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

  it("asks the server whether there is a session: a 401 from who-am-I is unauthorized and ends the session here", async () => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(jsonResponse({ detail: "Not signed in" }, { status: 401 }));
    const { client, onUnauthorized } = makeClient(fetchMock);

    await expect(client.auth.me()).rejects.toMatchObject({ kind: "unauthorized", status: 401 });
    const { url, init } = lastRequest(fetchMock);
    expect(url).toBe("/api/auth/me");
    expect(init.credentials).toBe("include");
    expect(onUnauthorized).toHaveBeenCalledTimes(1);
  });
});

describe("createApiClient: each call's request", () => {
  type Call = [name: string, call: (client: ReturnType<typeof makeClient>["client"]) => Promise<unknown>, method: string, url: string, body?: unknown];

  // Each call is sent once, with the session and no Authorization header, to its path, with its JSON body if any; an
  // empty answer resolves to nothing.
  const CALLS: Call[] = [
    ["lists a page's attachments", (c) => c.attachments.list("h1", "p1"), "GET", "/api/hubs/h1/pages/p1/attachments"],
    ["lists an attachment's versions", (c) => c.attachments.versions("h1", "p1", "a1"), "GET", "/api/hubs/h1/pages/p1/attachments/a1/versions"],
    ["deletes an attachment", (c) => c.attachments.remove("h1", "p1", "a1"), "DELETE", "/api/hubs/h1/pages/p1/attachments/a1"],
    ["deletes a page", (c) => c.pages.remove("h1", "p1"), "DELETE", "/api/hubs/h1/pages/p1"],
    ["tries a page version again", (c) => c.pages.tryAgain("h1", "p1", "v2"), "POST", "/api/hubs/h1/pages/p1/versions/v2/try-again"],
    ["tries an attachment version again", (c) => c.attachments.tryAgain("h1", "p1", "a1", "av3"), "POST", "/api/hubs/h1/pages/p1/attachments/a1/versions/av3/try-again"],
    ["reads the needs attention list", (c) => c.needsAttention.list("h1"), "GET", "/api/hubs/h1/needs-attention"],
    ["takes a version off it", (c) => c.needsAttention.takeOff("h1", "v2"), "DELETE", "/api/hubs/h1/needs-attention/v2"],
    ["approves a held version", (c) => c.needsAttention.approve("h1", "v2"), "POST", "/api/hubs/h1/needs-attention/v2/approve"],
    ["rejects one with a note", (c) => c.needsAttention.reject("h1", "v3", "Quote it instead."), "POST", "/api/hubs/h1/needs-attention/v3/reject", { note: "Quote it instead." }],
    ["reads the gap report", (c) => c.gapReport.read("h1"), "GET", "/api/hubs/h1/gap-report"],
    ["reads the question records", (c) => c.questionRecords.list("h1"), "GET", "/api/hubs/h1/question-records"],
    [
      "reads them with only the filters given",
      (c) => c.questionRecords.list("h1", { end: "not_found", from: "2026-11-01", to: undefined, page: 2 }),
      "GET",
      "/api/hubs/h1/question-records?end=not_found&from=2026-11-01&page=2",
    ],
    ["reads the indexing overview", (c) => c.indexing.overview(), "GET", "/api/admin/indexing"],
    ["hurries delayed work", (c) => c.indexing.hurry(), "POST", "/api/admin/indexing/hurry"],
    ["lists invitations", (c) => c.invitations.list(), "GET", "/api/invitations"],
    ["resends one", (c) => c.invitations.resend("i1"), "POST", "/api/invitations/i1/resend"],
    ["revokes one", (c) => c.invitations.revoke("i1"), "DELETE", "/api/invitations/i1"],
    ["signs out", (c) => c.auth.signOut(), "POST", "/api/auth/sign-out"],
    ["reads the two-step sign-in settings", (c) => c.twoStepSignIn.settings(), "GET", "/api/admin/two-step-sign-in"],
    ["changes them", (c) => c.twoStepSignIn.changeSettings({ requirement: "required" }), "PUT", "/api/admin/two-step-sign-in", { requirement: "required" }],
    // Remembering is switched off with null, which is sent and not left out.
    [
      "switches remembering off",
      (c) => c.twoStepSignIn.changeSettings({ remembered_browser_days: null }),
      "PUT",
      "/api/admin/two-step-sign-in",
      { remembered_browser_days: null },
    ],
    ["reads the period of restoring", (c) => c.periodOfRestoring.get(), "GET", "/api/admin/period-of-restoring"],
    ["sets it", (c) => c.periodOfRestoring.set(90), "PUT", "/api/admin/period-of-restoring", { restorable_days: 90 }],
    ["reads for how long question records are kept", (c) => c.questionRecordsPeriod.get(), "GET", "/api/admin/question-records-period"],
    ["sets it", (c) => c.questionRecordsPeriod.set(90), "PUT", "/api/admin/question-records-period", { kept_days: 90 }],
    ["reads the link lifetimes", (c) => c.linkLifetimes.get(), "GET", "/api/admin/link-lifetimes"],
    [
      "sets them",
      (c) => c.linkLifetimes.set({ invitation_hours: 24, reset_link_hours: 2 }),
      "PUT",
      "/api/admin/link-lifetimes",
      { invitation_hours: 24, reset_link_hours: 2 },
    ],
    ["reads the session times", (c) => c.sessionTimes.get(), "GET", "/api/admin/sessions"],
    [
      "sets them",
      (c) => c.sessionTimes.set({ idle_minutes: 15, lifetime_hours: 8 }),
      "PUT",
      "/api/admin/sessions",
      { idle_minutes: 15, lifetime_hours: 8 },
    ],
    ["reads the lockout", (c) => c.lockout.get(), "GET", "/api/admin/lockout"],
    ["reads the password rule", (c) => c.passwordRule.get(), "GET", "/api/admin/password-rule"],
    ["reads the lengths in force for anyone", (c) => c.auth.passwordRule(), "GET", "/api/auth/password-rule"],
    ["sets it", (c) => c.passwordRule.set({ shortest: 8, longest: 64 }), "PUT", "/api/admin/password-rule", { shortest: 8, longest: 64 }],
    ["reads the request limit", (c) => c.requestLimit.get(), "GET", "/api/admin/request-limit"],
    ["sets it", (c) => c.requestLimit.set({ per_minute: 30 }), "PUT", "/api/admin/request-limit", { per_minute: 30 }],
    ["reads the link interval", (c) => c.linkInterval.get(), "GET", "/api/admin/link-interval"],
    ["sets it", (c) => c.linkInterval.set({ minutes: 5 }), "PUT", "/api/admin/link-interval", { minutes: 5 }],
    ["reads the security events", (c) => c.securityEvents.list(), "GET", "/api/admin/security-events"],
    [
      "reads them with only the filters given",
      (c) => c.securityEvents.list({ type: "provider_switched_off", outcome: undefined, hub_id: "h1", page: 2 }),
      "GET",
      "/api/admin/security-events?type=provider_switched_off&hub_id=h1&page=2",
    ],
    ["reads the usage", (c) => c.usage.read(), "GET", "/api/admin/usage"],
    [
      "reads it with only the period given",
      (c) => c.usage.read({ from: "2026-11-01T00:00:00.000Z", to: undefined }),
      "GET",
      "/api/admin/usage?from=2026-11-01T00%3A00%3A00.000Z",
    ],
    [
      "begins a move of the authenticator",
      (c) => c.auth.beginAuthenticatorMove({ password: "the-password", code: "123456" }),
      "POST",
      "/api/auth/authenticator/move",
      { password: "the-password", code: "123456" },
    ],
    [
      "turns the authenticator off",
      (c) => c.auth.turnOffAuthenticator({ password: "the-password", code: "654321" }),
      "POST",
      "/api/auth/authenticator/turn-off",
      { password: "the-password", code: "654321" },
    ],
    ["resets another user's authenticator", (c) => c.users.resetAuthenticator("u2"), "POST", "/api/users/u2/authenticator/reset"],
    ["forgets the remembered browsers", (c) => c.auth.forgetRememberedBrowsers(), "DELETE", "/api/auth/remembered-browsers"],
    ["asks for a reset link", (c) => c.auth.requestPasswordReset("nina@example.com"), "POST", "/api/auth/password-reset", { email: "nina@example.com" }],
    // The address goes as typed.
    ["asks for an unlock link", (c) => c.auth.requestUnlockLink("Nina@example.com"), "POST", "/api/auth/unlock-link", { email: "Nina@example.com" }],
    ["uses an unlock link", (c) => c.auth.unlock("link-token"), "POST", "/api/auth/unlock", { token: "link-token" }],
    // The link gives no session, so no user is loaded after it.
    [
      "uses a reset link",
      (c) => c.auth.resetPassword({ token: "link-token", password: "a-long-enough-password" }),
      "POST",
      "/api/auth/password-reset/confirm",
      { token: "link-token", password: "a-long-enough-password" },
    ],
    ["renames a chat session", (c) => c.chat.renameSession("s1", "Holiday rules"), "PATCH", "/api/chat/sessions/s1", { title: "Holiday rules" }],
  ];

  it.each(CALLS)("%s", async (_name, call, method, url, body) => {
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(new Response(null, { status: 204 }));
    const { client, onUnauthorized } = makeClient(fetchMock);

    await expect(call(client)).resolves.toBeUndefined();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const { url: sent, init } = lastRequest(fetchMock);
    expect([sent, init.method ?? "GET"]).toEqual([url, method]);
    expect(init.credentials).toBe("include");
    expect((init.headers as Record<string, string> | undefined)?.Authorization).toBeUndefined();
    expect(init.body === undefined ? undefined : JSON.parse(init.body as string)).toEqual(body);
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
