import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import type { SecurityEventPublic } from "@/lib/api";
import { fakeHub, fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import SecurityEventsPage from "./page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const root = fakeUser({ email: "root@example.com", full_name: "Root", role: "admin" });
const tea = fakeHub({ name: "Tea" });

const event = (overrides: Partial<SecurityEventPublic>): SecurityEventPublic => ({
  occurred_at: "2026-11-20T10:00:00Z",
  type: "provider_switched_on",
  actor: { id: root.id, name: "Root", email: root.email },
  actor_email: null,
  by_operator: false,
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
  it("lists the events in the server's order with who, what, the hub, the outcome, the address and the details", async () => {
    renderWithApi(
      <SecurityEventsPage />,
      wiki([
        event({ occurred_at: "2026-11-21T10:00:00Z", hub: { id: tea.id, name: "Tea" }, outcome: "refused" }),
        event({ type: "provider_switched_off", details: { hubs_given_the_default: 2 } }),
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

  it("shows a setting's old or new value that is none as none", async () => {
    renderWithApi(
      <SecurityEventsPage />,
      wiki([
        event({
          type: "remembered_browsers_period_set",
          object_type: null,
          object_id: null,
          details: { remembered_browser_days_before: 7, remembered_browser_days_after: null },
        }),
      ])
    );

    expect(
      await screen.findByText("remembered browser days before: 7, remembered browser days after: none")
    ).toBeTruthy();
  });

  it("asks for the page and the filters chosen, and shows the page the server answers", async () => {
    const api = wiki([]);
    // The server's answer to each page and filter: its page of events and how many there are.
    const list = vi.spyOn(api.securityEvents, "list").mockImplementation(async (filters = {}) => {
      const page = filters.page ?? 1;
      if (filters.type) return { events: [event({ type: filters.type })], page, pages: 1, total: 1 };
      const total = filters.outcome ? 51 : 52;
      const count = page === 1 ? 50 : total - 50;
      return { events: Array.from({ length: count }, () => event({})), page, pages: 2, total };
    });
    renderWithApi(<SecurityEventsPage />, api);

    await screen.findByText("Page 1 of 2, 52 events");
    expect(rows()).toHaveLength(50);
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await screen.findByText("Page 2 of 2, 52 events");
    expect(rows()).toHaveLength(2);
    expect(list).toHaveBeenLastCalledWith(expect.objectContaining({ page: 2, type: undefined }));

    // A filter goes back to the first page.
    fireEvent.change(screen.getByLabelText("Type"), { target: { value: "provider_switched_off" } });
    await screen.findByText("Page 1 of 1, 1 event");
    expect(list).toHaveBeenLastCalledWith(expect.objectContaining({ page: 1, type: "provider_switched_off" }));
    fireEvent.change(screen.getByLabelText("Type"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Outcome"), { target: { value: "success" } });
    await screen.findByText("Page 1 of 2, 51 events");
    expect(list).toHaveBeenLastCalledWith(expect.objectContaining({ page: 1, type: undefined, outcome: "success" }));
  });

  it("names the operator as who acted for an event of the operator's, done on the server", async () => {
    renderWithApi(
      <SecurityEventsPage />,
      wiki([
        event({
          type: "stored_data_re_encrypted",
          actor: null,
          by_operator: true,
          object_type: null,
          object_id: null,
          source_address: null,
          details: { key_number: 2 },
        }),
      ])
    );

    await screen.findByText("Operator");
    const [row] = rows();
    expect(within(row).getByText("Stored data re-encrypted")).toBeTruthy();
    expect(within(row).getByText("key number: 2")).toBeTruthy();
  });

  it("says when there are no events", async () => {
    renderWithApi(<SecurityEventsPage />, wiki([]));

    expect(await screen.findByText("No security events.")).toBeTruthy();
  });

});
