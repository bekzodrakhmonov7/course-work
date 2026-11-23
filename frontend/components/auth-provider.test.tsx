import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { createApiClient } from "@/lib/api";
import { AuthProvider, useApi, useAuth } from "./auth-provider";

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const ME = {
  id: "u1",
  email: "nina@example.com",
  full_name: "Nina Novak",
  is_active: true,
  role: "user",
  created_at: "2026-01-01T00:00:00Z",
  has_authenticator: false,
  set_up_due: false,
  two_step_sign_in_required: false,
  restorable_days: 30,
};

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

let signOut: (() => Promise<void>) | null = null;

function Probe() {
  const auth = useAuth();
  const api = useApi();
  signOut = auth.signOut;
  if (auth.isLoading) return <p>loading</p>;
  return (
    <>
      <p>{auth.user ? `signed in as ${auth.user.email}` : "signed out"}</p>
      <p>{api ? "client" : "no client"}</p>
    </>
  );
}

/** AuthProvider over the real client, with `fetch` answering as `answer` says. */
function renderOver(answer: (url: string, init?: RequestInit) => Response | Promise<Response>) {
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => answer(String(input), init));
  const client = createApiClient({ fetch: fetchMock, baseUrl: "/api" });
  render(
    <AuthProvider client={client}>
      <Probe />
    </AuthProvider>
  );
  return fetchMock;
}

describe("AuthProvider", () => {
  it("asks the server who is signed in, with the session cookie and no token, and gives the client", async () => {
    const fetchMock = renderOver(() => json(ME));

    expect(await screen.findByText("signed in as nina@example.com")).toBeTruthy();
    expect(screen.getByText("client")).toBeTruthy();
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toBe("/api/auth/me");
    expect(init?.credentials).toBe("include");
    expect((init?.headers as Record<string, string>).Authorization).toBeUndefined();
  });

  it("is signed out when who-am-I answers 401, and gives no client", async () => {
    renderOver(() => json({ detail: "Not signed in" }, 401));

    expect(await screen.findByText("signed out")).toBeTruthy();
    expect(screen.getByText("no client")).toBeTruthy();
  });

  it("removes a session token the prototype left in storage, and sends it nowhere", async () => {
    localStorage.setItem("course_work_token", "an-old-token");
    localStorage.setItem("course_work_remembered_browser:nina@example.com", "browser");
    const fetchMock = renderOver(() => json({ detail: "Not signed in" }, 401));

    expect(await screen.findByText("signed out")).toBeTruthy();
    expect(localStorage.getItem("course_work_token")).toBeNull();
    // The token of a remembered browser is not a session: it stays.
    expect(localStorage.getItem("course_work_remembered_browser:nina@example.com")).toBe("browser");
    for (const [, init] of fetchMock.mock.calls) {
      expect(JSON.stringify(init?.headers ?? {})).not.toContain("an-old-token");
    }
  });

  it("signs out on the server, then here", async () => {
    const fetchMock = renderOver((url) => (url === "/api/auth/sign-out" ? new Response(null, { status: 204 }) : json(ME)));
    await screen.findByText("signed in as nina@example.com");

    await act(() => signOut!());

    expect(screen.getByText("signed out")).toBeTruthy();
    expect(screen.getByText("no client")).toBeTruthy();
    const [url, init] = fetchMock.mock.calls.at(-1)!;
    expect(String(url)).toBe("/api/auth/sign-out");
    expect(init?.method).toBe("POST");
    expect(init?.credentials).toBe("include");
  });

  it("stays signed in when the server cannot be reached, so the session is not left open behind a signed-out page", async () => {
    renderOver((url) => {
      if (url === "/api/auth/sign-out") throw new TypeError("Failed to fetch");
      return json(ME);
    });
    await screen.findByText("signed in as nina@example.com");

    await act(() => expect(signOut!()).rejects.toThrow());

    expect(screen.getByText("signed in as nina@example.com")).toBeTruthy();
  });

  it("is signed out when the server says the session had already ended", async () => {
    renderOver((url) => {
      if (url === "/api/auth/sign-out") return json({ detail: "Could not validate credentials" }, 401);
      return json(ME);
    });
    await screen.findByText("signed in as nina@example.com");

    await act(() => signOut!());

    await waitFor(() => expect(screen.getByText("signed out")).toBeTruthy());
  });
});
