import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { fakeHub, fakeHubModels, fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import IndexingPage from "./page";

// The page only redirects through the router; nothing here navigates.
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace, back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  replace.mockClear();
});

const MODEL_DOWN = "embedding provider failed (ConnectionError)";
const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });
const minutesAgo = (minutes: number) => new Date(Date.now() - minutes * 60_000).toISOString();

/** A wiki with the hubs Tea, delayed by the embedding model and rebuilding, and Coffee, with nothing waiting. */
function wikiWithDelays() {
  const tea = fakeHub({ name: "Tea" });
  const coffee = fakeHub({ name: "Coffee" });
  const { api } = signedInFakeApi({
    currentUser: systemAdministrator(),
    hubs: [tea, coffee],
    indexing: {
      [tea.id]: {
        waiting: 3,
        delayed: 2,
        delay_reasons: [{ reason: MODEL_DOWN, versions: 2 }],
        oldest_delayed_saved_at: minutesAgo(20),
        rebuild: { done: 1, left: 2 },
      },
    },
  });
  return { api, tea, coffee };
}

const rowOf = async (name: string) => (await screen.findByText(name)).closest("tr") as HTMLElement;

describe("IndexingPage", () => {
  it("shows each hub with the versions waiting and delayed, the causes, the oldest delay and the rebuild", async () => {
    const { api } = wikiWithDelays();
    renderWithApi(<IndexingPage />, api);

    const tea = within(await rowOf("Tea"));
    expect(tea.getByText("3")).toBeTruthy();
    expect(tea.getByText("2")).toBeTruthy();
    expect(tea.getByText(`${MODEL_DOWN} (2)`)).toBeTruthy();
    expect(tea.getByText("20m ago")).toBeTruthy();
    expect(tea.getByText("1 of 3 versions done")).toBeTruthy();

    const coffee = within(await rowOf("Coffee"));
    expect(coffee.getAllByText("0")).toHaveLength(2);
    expect(coffee.queryByText(/versions done/)).toBeNull();
  });

  it("marks a hub without its embedding model, whose passages wait for it, and no other hub", async () => {
    const { api, tea } = wikiWithDelays();
    api.state.hubModels[tea.id] = fakeHubModels({ embedding_model: { provider: "local", name: "no-longer-registered" } });
    renderWithApi(<IndexingPage />, api);

    expect(within(await rowOf("Tea")).getByText("Unavailable: passages wait for its embedding model")).toBeTruthy();
    expect(within(await rowOf("Coffee")).queryByText(/Unavailable/)).toBeNull();
  });

  it("counts the versions whose passages wait for the hub's embedding model, apart from the rebuild", async () => {
    const { api, tea } = wikiWithDelays();
    api.state.indexing[tea.id] = { ...api.state.indexing[tea.id], waiting_for_embedding_model: 2 };
    renderWithApi(<IndexingPage />, api);

    expect(within(await rowOf("Tea")).getByText("2 versions")).toBeTruthy();
    expect(within(await rowOf("Tea")).getByText("1 of 3 versions done")).toBeTruthy();
    expect(within(await rowOf("Coffee")).queryByText(/^\d+ versions?$/)).toBeNull();
  });

  it("tries the delayed work now and says how much", async () => {
    const { api } = wikiWithDelays();
    renderWithApi(<IndexingPage />, api);

    fireEvent.click(await screen.findByRole("button", { name: "Try delayed work now" }));

    expect(await screen.findByText("2 delayed versions tried again now.")).toBeTruthy();
    expect(api.state.hurried).toBe(1);
  });

  it("sends a user who is not a system administrator away", async () => {
    const { api } = signedInFakeApi({ currentUser: fakeUser({ role: "user" }) });
    renderWithApi(<IndexingPage />, api);

    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    expect(screen.queryByRole("button", { name: "Try delayed work now" })).toBeNull();
  });
});
