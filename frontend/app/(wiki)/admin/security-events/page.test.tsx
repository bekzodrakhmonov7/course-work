import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import type { SecurityEventPublic } from "@/lib/api";
import { fakeHub, fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import SecurityEventsPage from "./page";

const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace, back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  replace.mockClear();
});

const root = fakeUser({ email: "root@example.com", full_name: "Root", role: "admin" });
const tea = fakeHub({ name: "Tea" });

const event = (overrides: Partial<SecurityEventPublic>): SecurityEventPublic => ({
  occurred_at: "2026-11-20T10:00:00Z",
  type: "provider_switched_on",
  actor: { id: root.id, name: "Root", email: root.email },
  actor_email: null,
  object_type: "provider",
  object_id: "acme",
  hub: null,
  outcome: "success",
  source_address: "10.0.0.1",
  details: {},
  ...overrides,
});

function wiki(securityEvents: SecurityEventPublic[], currentUser = root) {
  return signedInFakeApi({ currentUser, users: [root], hubs: [tea], securityEvents }).api;
}

const rows = () => screen.getAllByRole("row").slice(1);

describe("SecurityEventsPage", () => {
  it("lists the events newest first with who, what, the hub, the outcome, the address and the details", async () => {
    renderWithApi(
      <SecurityEventsPage />,
      wiki([
        event({ type: "provider_switched_off", details: { hubs_given_the_default: 2 } }),
        event({ occurred_at: "2026-11-21T10:00:00Z", hub: { id: tea.id, name: "Tea" }, outcome: "refused" }),
      ])
    );

    await screen.findAllByText("10.0.0.1");
    const [newest, oldest] = rows();
    expect(within(newest).getByText("Provider switched on")).toBeTruthy();
    expect(within(newest).getByText("Tea")).toBeTruthy();
    expect(within(newest).getByText("Refused")).toBeTruthy();
    expect(within(oldest).getByText("Root")).toBeTruthy();
    expect(within(oldest).getByText("Provider acme")).toBeTruthy();
    expect(within(oldest).getByText("10.0.0.1")).toBeTruthy();
    expect(within(oldest).getByText("hubs given the default: 2")).toBeTruthy();
    expect(screen.queryByRole("columnheader", { name: /question|answer|text/i })).toBeNull();
  });

  it("filters by type and outcome and pages 50 at a time", async () => {
    const many = Array.from({ length: 51 }, (_, i) =>
      event({ occurred_at: new Date(Date.UTC(2026, 10, 1, 0, i)).toISOString() })
    );
    renderWithApi(
      <SecurityEventsPage />,
      wiki([...many, event({ occurred_at: "2026-11-21T10:00:00Z", type: "provider_switched_off", outcome: "failure" })])
    );

    await screen.findByText("Page 1 of 2, 52 events");
    expect(rows()).toHaveLength(50);
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await screen.findByText("Page 2 of 2, 52 events");
    expect(rows()).toHaveLength(2);

    fireEvent.change(screen.getByLabelText("Type"), { target: { value: "provider_switched_off" } });
    await screen.findByText("Page 1 of 1, 1 event");
    fireEvent.change(screen.getByLabelText("Type"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Outcome"), { target: { value: "success" } });
    await screen.findByText("Page 1 of 2, 51 events");
  });

  it("says when there are no events", async () => {
    renderWithApi(<SecurityEventsPage />, wiki([]));

    expect(await screen.findByText("No security events.")).toBeTruthy();
  });

  it("sends anyone but a system administrator to the dashboard", async () => {
    renderWithApi(<SecurityEventsPage />, wiki([], fakeUser({ email: "ann@example.com" })));

    expect(replace).toHaveBeenCalledWith("/dashboard");
  });
});
