import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import type { ProviderPublic } from "@/lib/api";
import { fakeHub, fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import ProvidersPage from "./page";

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

const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });

/** The on-premises provider "local", with the defaults, and the cloud provider "acme", which hubs use. */
function wikiWithProviders() {
  const local: ProviderPublic = {
    name: "local",
    location: "on_premises",
    models: [
      { name: "qwen3:8b", purpose: "answering" },
      { name: "bge-m3", purpose: "embedding" },
    ],
    switched_on: true,
    hubs: { answering: 1, embedding: 2 },
  };
  const acme: ProviderPublic = {
    name: "acme",
    location: "cloud",
    models: [
      { name: "acme-large", purpose: "answering" },
      { name: "acme-embed", purpose: "embedding" },
    ],
    switched_on: true,
    hubs: { answering: 3, embedding: 1 },
  };
  return signedInFakeApi({
    currentUser: systemAdministrator(),
    hubs: [fakeHub({ name: "Tea", description: "Secret recipes" })],
    providers: [local, acme],
  }).api;
}

const rowOf = async (name: string) => (await screen.findByText(name)).closest("tr") as HTMLElement;
/** The counts in a provider's row: answering, indexed, in this order. */
const countsIn = (row: HTMLElement) =>
  ["Hubs answering by it", "Hubs indexed by it"].map(
    (label) => within(row).getByLabelText(label).textContent
  );

describe("ProvidersPage", () => {
  it("shows each provider with its location, its models, whether it is switched on and its hubs in counts only", async () => {
    renderWithApi(<ProvidersPage />, wikiWithProviders());

    const acme = await rowOf("acme");
    expect(within(acme).getByText("Cloud")).toBeTruthy();
    expect(within(acme).getByText("acme-large (answering)")).toBeTruthy();
    expect(within(acme).getByText("acme-embed (embedding)")).toBeTruthy();
    expect(within(acme).getByText("Switched on")).toBeTruthy();
    expect(countsIn(acme)).toEqual(["3", "1"]);

    const local = await rowOf("local");
    expect(within(local).getByText("On-premises")).toBeTruthy();
    expect(countsIn(local)).toEqual(["1", "2"]);
    expect(screen.queryByText(/scanning/)).toBeNull();

    expect(screen.getByText(/registered in the installation's configuration/)).toBeTruthy();
    expect(screen.queryByText(/Tea|Secret recipes/)).toBeNull();
  });

  it("offers no switch for the on-premises provider", async () => {
    renderWithApi(<ProvidersPage />, wikiWithProviders());

    expect(within(await rowOf("local")).queryByRole("button")).toBeNull();
    expect(within(await rowOf("acme")).getByRole("button", { name: "Switch off" })).toBeTruthy();
  });

  it("switches a cloud provider off only after showing what it would do and a confirmation", async () => {
    const api = wikiWithProviders();
    const switchOff = vi.spyOn(api.providers, "switchOff");
    renderWithApi(<ProvidersPage />, api);

    fireEvent.click(within(await rowOf("acme")).getByRole("button", { name: "Switch off" }));
    const dialog = within(await screen.findByRole("dialog"));
    expect(await dialog.findByText(/3 hubs answer by it/)).toBeTruthy();
    expect(dialog.queryByText(/scan/)).toBeNull();
    expect(dialog.getByText(/1 hub is indexed by it/)).toBeTruthy();
    expect(dialog.getByText(/takes no question while the provider is off/)).toBeTruthy();
    expect(dialog.getByText(/nothing more is sent to acme, not even by indexing already under way/)).toBeTruthy();
    expect(dialog.queryByText(/Tea|Secret recipes/)).toBeNull();
    expect(switchOff).not.toHaveBeenCalled();
    // The server gives its answering hubs the default; it answers with the counts as they are then.
    api.state.providers[1].hubs.answering = 0;

    fireEvent.click(dialog.getByRole("button", { name: "Switch off" }));

    await vi.waitFor(() => expect(within(screen.getByText("acme").closest("tr")!).getByText("Switched off")).toBeTruthy());
    // The hub indexed by it keeps its embedding model.
    expect(countsIn(await rowOf("acme"))).toEqual(["0", "1"]);
    expect(switchOff).toHaveBeenCalledWith("acme");
  });

  it("sends nothing when switching off is cancelled", async () => {
    const api = wikiWithProviders();
    const switchOff = vi.spyOn(api.providers, "switchOff");
    renderWithApi(<ProvidersPage />, api);

    fireEvent.click(within(await rowOf("acme")).getByRole("button", { name: "Switch off" }));
    const dialog = within(await screen.findByRole("dialog"));
    await dialog.findByText(/3 hubs answer by it/);
    fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));

    expect(switchOff).not.toHaveBeenCalled();
    expect(within(await rowOf("acme")).getByText("Switched on")).toBeTruthy();
  });

  it("switches a provider on again, saying that no hub changes, and leaves the counts as they were", async () => {
    const api = wikiWithProviders();
    // Switched off before: its answering hubs were given the default.
    Object.assign(api.state.providers[1], { switched_on: false, hubs: { answering: 0, embedding: 1 } });
    renderWithApi(<ProvidersPage />, api);

    fireEvent.click(within(await rowOf("acme")).getByRole("button", { name: "Switch on" }));
    const dialog = within(await screen.findByRole("dialog"));
    expect(dialog.getByText(/No hub's answering model changes/)).toBeTruthy();
    expect(dialog.getByText(/take questions again on their own/)).toBeTruthy();
    fireEvent.click(dialog.getByRole("button", { name: "Switch on" }));

    await vi.waitFor(() => expect(within(screen.getByText("acme").closest("tr")!).getByText("Switched on")).toBeTruthy());
    // The hub indexed by it keeps its embedding model.
    expect(countsIn(await rowOf("acme"))).toEqual(["0", "1"]);
  });

  it("sends anyone but a system administrator away and loads nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: fakeUser({ role: "user" }) });
    const list = vi.spyOn(api.providers, "list");
    renderWithApi(<ProvidersPage />, api);

    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    expect(list).not.toHaveBeenCalled();
  });
});
