import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import type { ProviderPublic } from "@/lib/api";
import { fakeHub, fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import ProvidersPage from "./page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });

/** A model as the registry lists it, with no marks unless given. */
const model = (name: string, purpose: ProviderPublic["models"][number]["purpose"], more = {}) => ({
  name,
  purpose,
  dimensions: null,
  default: false,
  limit: null,
  takes_no_temperature: false,
  no_thinking: false,
  ...more,
});

/**
 * The on-premises provider "local", with the defaults, the reranking model's provider "reranking", and the cloud
 * provider "acme", which hubs use and which has an access key.
 */
function wikiWithProviders() {
  const local: ProviderPublic = {
    name: "local",
    kind: "ollama",
    address: "http://ollama:11434",
    location: "on_premises",
    access_key_set: false,
    models: [
      model("qwen3:8b", "answering", { default: true, no_thinking: true }),
      model("bge-m3", "embedding", { default: true, dimensions: 1024 }),
    ],
    switched_on: true,
    hubs: { answering: 1, embedding: 2 },
  };
  const reranking: ProviderPublic = {
    name: "reranking",
    kind: "tei",
    address: "http://reranking:80",
    location: "on_premises",
    access_key_set: false,
    models: [model("bge-reranker-v2-m3", "reranking", { default: true, limit: 0.42 })],
    switched_on: true,
    hubs: { answering: 0, embedding: 0 },
  };
  const acme: ProviderPublic = {
    name: "acme",
    kind: "openai",
    address: "https://api.acme.example/v1",
    location: "cloud",
    access_key_set: true,
    models: [
      model("acme-large", "answering", { takes_no_temperature: true }),
      model("acme-embed", "embedding", { dimensions: 768 }),
    ],
    switched_on: true,
    hubs: { answering: 3, embedding: 1 },
  };
  return signedInFakeApi({
    currentUser: systemAdministrator(),
    hubs: [fakeHub({ name: "Tea", description: "Secret recipes" })],
    providers: [local, reranking, acme],
  }).api;
}

const rowOf = async (name: string) => (await screen.findByText(name)).closest("tr") as HTMLElement;
/** The counts in a provider's row: answering, indexed, in this order. */
const countsIn = (row: HTMLElement) =>
  ["Hubs answering by it", "Hubs indexed by it"].map(
    (label) => within(row).getByLabelText(label).textContent
  );

describe("ProvidersPage", () => {
  it("shows the registry read-only: each provider's kind, address, location, access key, models, switch and hubs in counts only", async () => {
    renderWithApi(<ProvidersPage />, wikiWithProviders());

    const acme = await rowOf("acme");
    expect(within(acme).getByText("openai")).toBeTruthy();
    expect(within(acme).getByText("https://api.acme.example/v1")).toBeTruthy();
    expect(within(acme).getByText("Cloud")).toBeTruthy();
    expect(within(acme).getByText("Access key set")).toBeTruthy();
    expect(within(acme).getByText("acme-large (answering, takes no temperature)")).toBeTruthy();
    expect(within(acme).getByText("acme-embed (embedding, 768 dimensions)")).toBeTruthy();
    expect(within(acme).getByText("Switched on")).toBeTruthy();
    expect(countsIn(acme)).toEqual(["3", "1"]);

    const local = await rowOf("local");
    expect(within(local).getByText("On-premises")).toBeTruthy();
    expect(within(local).getByText("No access key")).toBeTruthy();
    expect(within(local).getByText("qwen3:8b (answering, default, no thinking)")).toBeTruthy();
    expect(within(local).getByText("bge-m3 (embedding, default, 1024 dimensions)")).toBeTruthy();
    expect(countsIn(local)).toEqual(["1", "2"]);
    expect(within(await rowOf("reranking")).getByText("bge-reranker-v2-m3 (reranking, limit 0.42)")).toBeTruthy();
    expect(screen.queryByText(/scanning/)).toBeNull();

    expect(screen.queryByText(/No model is registered/)).toBeNull();
    expect(screen.queryByText(/Tea|Secret recipes/)).toBeNull();
  });

  it("says that no question can be answered while no model is registered", async () => {
    renderWithApi(<ProvidersPage />, signedInFakeApi({ currentUser: systemAdministrator(), providers: [] }).api);

    expect(await screen.findByText(/No model is registered, so no question can be answered/)).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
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
    api.state.providers[2].hubs.answering = 0;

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
    Object.assign(api.state.providers[2], { switched_on: false, hubs: { answering: 0, embedding: 1 } });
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

});
