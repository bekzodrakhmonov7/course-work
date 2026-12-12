import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { ApiError, type ProviderPublic } from "@/lib/api";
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
    // The registry is set up from here.
    expect(screen.getByRole("button", { name: "Register a provider" })).toBeTruthy();
  });

  it("offers no switch for the on-premises provider", async () => {
    renderWithApi(<ProvidersPage />, wikiWithProviders());

    expect(within(await rowOf("local")).queryByRole("button", { name: /Switch/ })).toBeNull();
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

  describe("changing the registry", () => {
    const change = (name: string, value: string) =>
      fireEvent.change(within(screen.getByRole("dialog")).getByLabelText(name), { target: { value } });
    const press = (name: string) => fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name }));

    it("registers a provider with its name, kind, address, location and access key, shown afterwards only as set", async () => {
      const api = wikiWithProviders();
      const register = vi.spyOn(api.providers, "register");
      renderWithApi(<ProvidersPage />, api);

      fireEvent.click(await screen.findByRole("button", { name: "Register a provider" }));
      change("Name", "mistral");
      change("Kind", "openai");
      change("Address", "https://api.mistral.example/v1");
      change("Location", "cloud");
      change("Access key", "sk-secret");
      press("Register");

      const row = await rowOf("mistral");
      expect(register).toHaveBeenCalledWith({
        name: "mistral",
        kind: "openai",
        address: "https://api.mistral.example/v1",
        location: "cloud",
        access_key: "sk-secret",
      });
      expect(within(row).getByText("Access key set")).toBeTruthy();
      expect(within(row).getByText("Cloud")).toBeTruthy();
      expect(screen.queryByText("sk-secret")).toBeNull();
    });

    it("shows the server's sentence when registering is refused", async () => {
      const api = wikiWithProviders();
      vi.spyOn(api.providers, "register").mockRejectedValue(
        new ApiError('Provider "gpu": an on-premises provider needs its address.', 422)
      );
      renderWithApi(<ProvidersPage />, api);

      fireEvent.click(await screen.findByRole("button", { name: "Register a provider" }));
      change("Name", "gpu");
      press("Register");

      expect(await screen.findByText('Provider "gpu": an on-premises provider needs its address.')).toBeTruthy();
      expect(screen.getByRole("dialog")).toBeTruthy();
    });

    it("changes only a provider's address and access key, never its kind or location", async () => {
      const api = wikiWithProviders();
      const changeProvider = vi.spyOn(api.providers, "change");
      renderWithApi(<ProvidersPage />, api);

      fireEvent.click(within(await rowOf("local")).getByRole("button", { name: "Change" }));
      const dialog = within(screen.getByRole("dialog"));
      expect(dialog.queryByLabelText("Kind")).toBeNull();
      expect(dialog.queryByLabelText("Location")).toBeNull();
      expect((dialog.getByLabelText("Address") as HTMLInputElement).value).toBe("http://ollama:11434");
      change("Address", "http://ollama-2:11434");
      change("Access key", "a-new-key");
      press("Save");

      await vi.waitFor(() => expect(within(screen.getByText("local").closest("tr")!).getByText("Access key set")).toBeTruthy());
      expect(changeProvider).toHaveBeenCalledWith("local", { address: "http://ollama-2:11434", access_key: "a-new-key" });
      expect(within(await rowOf("local")).getByText("http://ollama-2:11434")).toBeTruthy();
    });

    it("keeps the access key when none is typed, and removes it only when asked", async () => {
      const api = wikiWithProviders();
      const changeProvider = vi.spyOn(api.providers, "change");
      renderWithApi(<ProvidersPage />, api);

      fireEvent.click(within(await rowOf("acme")).getByRole("button", { name: "Change" }));
      press("Save");
      await vi.waitFor(() => expect(changeProvider).toHaveBeenCalledWith("acme", { address: "https://api.acme.example/v1" }));

      fireEvent.click(within(await rowOf("acme")).getByRole("button", { name: "Change" }));
      fireEvent.click(within(screen.getByRole("dialog")).getByLabelText("Remove the access key"));
      press("Save");
      await vi.waitFor(() => expect(within(screen.getByText("acme").closest("tr")!).getByText("No access key")).toBeTruthy());
      expect(changeProvider).toHaveBeenLastCalledWith("acme", { address: "https://api.acme.example/v1", access_key: null });
    });

    it("adds a model with its purpose, dimensions and marks, and shows the warning of a provider that does not serve it", async () => {
      const api = wikiWithProviders();
      const addModel = vi.spyOn(api.providers, "addModel").mockImplementationOnce(async (name, added) => {
        api.state.providers[0].models.push(model(added.name, added.purpose, { dimensions: added.dimensions }));
        return {
          provider: structuredClone(api.state.providers[0]),
          warning: 'The provider "local" does not serve the model "nomic-embed"; the model was saved all the same.',
        };
      });
      renderWithApi(<ProvidersPage />, api);

      fireEvent.click(within(await rowOf("local")).getByRole("button", { name: "Add a model" }));
      change("Model name", "nomic-embed");
      change("Purpose", "embedding");
      change("Dimensions", "768");
      press("Add");

      expect(
        await screen.findByText('The provider "local" does not serve the model "nomic-embed"; the model was saved all the same.')
      ).toBeTruthy();
      expect(within(await rowOf("local")).getByText("nomic-embed (embedding, 768 dimensions)")).toBeTruthy();
      expect(addModel).toHaveBeenCalledWith("local", {
        name: "nomic-embed",
        purpose: "embedding",
        dimensions: 768,
        takes_no_temperature: false,
        no_thinking: false,
      });
    });

    it("adds an answering model with its marks and no dimensions", async () => {
      const api = wikiWithProviders();
      const addModel = vi.spyOn(api.providers, "addModel");
      renderWithApi(<ProvidersPage />, api);

      fireEvent.click(within(await rowOf("local")).getByRole("button", { name: "Add a model" }));
      change("Model name", "qwen3:14b");
      expect(within(screen.getByRole("dialog")).queryByLabelText("Dimensions")).toBeNull();
      fireEvent.click(within(screen.getByRole("dialog")).getByLabelText("Takes no temperature"));
      fireEvent.click(within(screen.getByRole("dialog")).getByLabelText("No thinking"));
      press("Add");

      expect(
        await within(await rowOf("local")).findByText("qwen3:14b (answering, takes no temperature, no thinking)")
      ).toBeTruthy();
      expect(addModel).toHaveBeenCalledWith("local", {
        name: "qwen3:14b",
        purpose: "answering",
        dimensions: null,
        takes_no_temperature: true,
        no_thinking: true,
      });
    });

    it("removes a model once confirmed, and shows the server's sentence naming the hubs that use one", async () => {
      const api = wikiWithProviders();
      const removeModel = vi.spyOn(api.providers, "removeModel");
      removeModel.mockRejectedValueOnce(
        new ApiError('The answering model "acme-large" of provider "acme" is used by the hubs "Tea".', 409)
      );
      renderWithApi(<ProvidersPage />, api);

      fireEvent.click(within(await rowOf("acme")).getByRole("button", { name: "Remove acme-large" }));
      press("Remove");
      expect(
        await screen.findByText('The answering model "acme-large" of provider "acme" is used by the hubs "Tea".')
      ).toBeTruthy();
      press("Cancel");

      fireEvent.click(within(await rowOf("acme")).getByRole("button", { name: "Remove acme-embed" }));
      press("Remove");

      await vi.waitFor(() => expect(within(screen.getByText("acme").closest("tr")!).queryByText(/acme-embed/)).toBeNull());
      expect(removeModel).toHaveBeenLastCalledWith("acme", "acme-embed", "embedding");
      expect(within(await rowOf("acme")).getByText(/acme-large/)).toBeTruthy();
    });

    it("removes a provider once confirmed, and shows the server's sentence naming the hubs that use it", async () => {
      const api = wikiWithProviders();
      const remove = vi.spyOn(api.providers, "remove");
      remove.mockRejectedValueOnce(new ApiError('The provider "acme" is used by the hubs "Tea".', 409));
      renderWithApi(<ProvidersPage />, api);

      fireEvent.click(within(await rowOf("acme")).getByRole("button", { name: "Remove the provider" }));
      press("Remove");
      expect(await screen.findByText('The provider "acme" is used by the hubs "Tea".')).toBeTruthy();
      press("Remove");

      await vi.waitFor(() => expect(screen.queryByText("acme")).toBeNull());
      expect(remove).toHaveBeenLastCalledWith("acme");
    });

    it("offers no change of the reranking and checking models' providers", async () => {
      renderWithApi(<ProvidersPage />, wikiWithProviders());

      expect(within(await rowOf("reranking")).queryByRole("button")).toBeNull();
    });
  });
});
