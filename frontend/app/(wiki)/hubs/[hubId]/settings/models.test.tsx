import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { HubRole, RegisteredModel } from "@/lib/api";
import { fakeHub, fakeHubModels, fakeMembership, fakePage, type FakeHubModels } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders } from "@/components/shell";
import HubLayout from "../layout";
import HubSettingsPage from "./page";

const params: { hubId?: string } = {};
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}/settings`,
  useRouter: () => ({ push: vi.fn(), replace, back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  replace.mockClear();
  localStorage.clear();
});

const CLOUD_ANSWERING = { provider: "cloud", name: "cloud-answering" };
const LOCAL_ANSWERING = { provider: "local", name: "local-answering" };
const DEFAULT_ENTRY = "The installation's default (now local-answering)";
const CLOUD_EMBEDDING = { provider: "cloud", name: "cloud-embedding" };

/**
 * The settings of the hub "Docs", which holds two pages, as a member with `role` sees them, the hub's model settings
 * being `models`.
 */
function renderSettings(
  { role = "admin", models, archived = false }: { role?: HubRole; models?: FakeHubModels; archived?: boolean } = {}
) {
  const hub = fakeHub({ name: "Docs", archived_at: archived ? "2026-11-17T09:30:00Z" : null });
  params.hubId = hub.id;
  const { api, user } = signedInFakeApi({
    hubs: [hub],
    pages: [fakePage({ hub_id: hub.id }), fakePage({ hub_id: hub.id })],
  });
  api.state.members.push(fakeMembership(hub.id, user.id, role));
  if (models) api.state.hubModels[hub.id] = models;
  const changeModels = vi.spyOn(api.hubs, "changeModels");
  renderWithApi(
    <WikiProviders>
      <HubLayout>
        <HubSettingsPage />
      </HubLayout>
    </WikiProviders>,
    api
  );
  return { api, hub, changeModels };
}

const onPremises = (models: RegisteredModel[]) => models.filter((m) => m.location === "on_premises");

/** The section, once the hub's models are loaded. */
const section = async () => within((await screen.findByLabelText("Model policy")).closest("section")!);
const offered = (label: string, within_: ReturnType<typeof within>) =>
  (within(within_.getByLabelText(label)).getAllByRole("option") as HTMLOptionElement[]).map((o) => o.textContent);
const chosen = (label: string, within_: ReturnType<typeof within>) =>
  (within_.getByLabelText(label) as HTMLSelectElement).selectedOptions[0].textContent;
/** What a locked dropdown shows, and that it cannot be changed. */
const shown = (label: string, within_: ReturnType<typeof within>) => {
  const field = within_.getByLabelText(label) as HTMLSelectElement;
  expect(field.disabled).toBe(true);
  return field.selectedOptions[0].textContent;
};
const choose = (label: string, text: string, within_: ReturnType<typeof within>) => {
  const select = within_.getByLabelText(label) as HTMLSelectElement;
  const option = [...select.options].find((o) => o.textContent === text)!;
  fireEvent.change(select, { target: { value: option.value } });
};

describe("the Models section of the hub's settings", () => {
  it("shows a new hub local only with the on-premises defaults, offering the answering models the server permits", async () => {
    const { api } = renderSettings();
    // The server offers a "local only" hub its on-premises answering models alone.
    api.state.registeredModels = onPremises(api.state.registeredModels);
    const models = await section();

    expect(shown("Model policy", models)).toBe("Local only");
    expect(chosen("Answering model", models)).toBe(DEFAULT_ENTRY);
    expect(shown("Embedding model", models)).toBe("bge-m3 (local)");
    expect(offered("Answering model", models)).toEqual([DEFAULT_ENTRY, "local-answering (local, on-premises)"]);
  });

  it("shows the policy and the embedding model the hub was created with read only, and offers no change of either", async () => {
    renderSettings({
      models: fakeHubModels({ policy: "any_configured_provider", embedding_model: CLOUD_EMBEDDING }),
    });
    const models = await section();

    expect(shown("Model policy", models)).toBe("Any configured provider");
    expect(shown("Embedding model", models)).toBe("cloud-embedding (cloud)");
    expect(models.getByText(/set when the hub was created, and nobody changes them/)).toBeTruthy();
    expect(models.getAllByRole("combobox").filter((c) => !(c as HTMLSelectElement).disabled)).toHaveLength(1);
  });

  it.each<HubRole>(["editor", "viewer"])("is not shown to a member with hub role %s", async (role) => {
    const { hub } = renderSettings({ role });

    await waitFor(() => expect(replace).toHaveBeenCalledWith(`/hubs/${hub.id}`));
    expect(screen.queryByRole("heading", { name: "Models" })).toBeNull();
  });

  it("keeps the default chosen by name by name, and returns to following the default on its entry", async () => {
    const { api, hub, changeModels } = renderSettings();
    const models = await section();

    choose("Answering model", "local-answering (local, on-premises)", models);
    await waitFor(() => expect(chosen("Answering model", models)).toBe("local-answering (local, on-premises)"));
    expect(api.state.hubModels[hub.id].answering_model).toEqual(LOCAL_ANSWERING);

    choose("Answering model", DEFAULT_ENTRY, models);
    await waitFor(() => expect(chosen("Answering model", models)).toBe(DEFAULT_ENTRY));
    expect(changeModels).toHaveBeenLastCalledWith(hub.id, { answering_model: "installation_default" });
    expect(api.state.hubModels[hub.id].answering_model).toBe("installation_default");
  });

  it("names the installation's default in its entry while the hub answers by a model chosen by name", async () => {
    renderSettings({ models: fakeHubModels({ policy: "any_configured_provider", answering_model: CLOUD_ANSWERING }) });
    const models = await section();

    expect(chosen("Answering model", models)).toBe("cloud-answering (cloud, cloud)");
    expect(offered("Answering model", models)[0]).toBe(DEFAULT_ENTRY);
  });

  it("changes the answering model at once, without a warning, and offers no scan's model", async () => {
    const { api, hub } = renderSettings({ models: fakeHubModels({ policy: "any_configured_provider" }) });
    const models = await section();

    choose("Answering model", "cloud-answering (cloud, cloud)", models);
    await waitFor(() => expect(api.state.hubModels[hub.id].answering_model).toEqual(CLOUD_ANSWERING));

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(models.queryByLabelText("Scan's model")).toBeNull();
  });

  it("offers what the server permits while a provider is switched off, and marks no model as replaced", async () => {
    const { api } = renderSettings({ models: fakeHubModels({ policy: "any_configured_provider" }) });
    api.state.providers = [
      { name: "cloud", location: "cloud", models: [], switched_on: false, hubs: { answering: 0, embedding: 0 } },
    ];
    // The server offers no model of a switched-off provider.
    api.state.registeredModels = onPremises(api.state.registeredModels);
    const models = await section();

    expect(offered("Answering model", models)).toEqual([DEFAULT_ENTRY, "local-answering (local, on-premises)"]);
    expect(models.queryByText(/Replaced/)).toBeNull();
  });

  it("is read-only in an archived hub", async () => {
    renderSettings({ archived: true });
    const models = await section();

    expect((models.getByLabelText("Answering model") as HTMLSelectElement).disabled).toBe(true);
  });
});
