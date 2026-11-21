import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { HubRole } from "@/lib/api";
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
const ANY_PROVIDER_WARNING =
  "The hub's passages, its questions and the earlier exchanges of its chat sessions may then be sent to the provider of each model you choose.";
const EMBEDDING_WARNING =
  "The hub takes no question until its passages are rebuilt by cloud-embedding. Until then you may choose another embedding model, which starts the rebuild again.";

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

/** The section, once the hub's models are loaded. */
const section = async () => within((await screen.findByLabelText("Model policy")).closest("section")!);
const offered = (label: string, within_: ReturnType<typeof within>) =>
  (within(within_.getByLabelText(label)).getAllByRole("option") as HTMLOptionElement[]).map((o) => o.textContent);
const chosen = (label: string, within_: ReturnType<typeof within>) =>
  (within_.getByLabelText(label) as HTMLSelectElement).selectedOptions[0].textContent;
const choose = (label: string, text: string, within_: ReturnType<typeof within>) => {
  const select = within_.getByLabelText(label) as HTMLSelectElement;
  const option = [...select.options].find((o) => o.textContent === text)!;
  fireEvent.change(select, { target: { value: option.value } });
};
const dialog = () => within(screen.getByRole("dialog"));

describe("the Models section of the hub's settings", () => {
  it("shows a new hub local only with the on-premises defaults, offering only on-premises models", async () => {
    renderSettings();
    const models = await section();

    expect(chosen("Model policy", models)).toBe("Local only");
    expect(chosen("Answering model", models)).toBe(DEFAULT_ENTRY);
    expect(chosen("Embedding model", models)).toBe("bge-m3 (local, on-premises)");
    expect(chosen("Scan's model", models)).toBe("Same as the answering model");
    expect(offered("Answering model", models)).toEqual([DEFAULT_ENTRY, "local-answering (local, on-premises)"]);
    expect(offered("Embedding model", models)).toEqual(["bge-m3 (local, on-premises)"]);
  });

  it.each<HubRole>(["editor", "viewer"])("is not shown to a member with hub role %s", async (role) => {
    const { hub } = renderSettings({ role });

    await waitFor(() => expect(replace).toHaveBeenCalledWith(`/hubs/${hub.id}`));
    expect(screen.queryByRole("heading", { name: "Models" })).toBeNull();
  });

  it("warns before any configured provider and sends nothing until it is confirmed", async () => {
    const { api, hub, changeModels } = renderSettings();
    const models = await section();

    choose("Model policy", "Any configured provider", models);
    expect(dialog().getByText(ANY_PROVIDER_WARNING)).toBeTruthy();
    fireEvent.click(dialog().getByRole("button", { name: "Cancel" }));
    expect(changeModels).not.toHaveBeenCalled();
    expect(chosen("Model policy", models)).toBe("Local only");

    choose("Model policy", "Any configured provider", models);
    fireEvent.click(dialog().getByRole("button", { name: "Change" }));

    await waitFor(() => expect(chosen("Model policy", models)).toBe("Any configured provider"));
    expect(api.state.hubModels[hub.id].policy).toBe("any_configured_provider");
    expect(offered("Answering model", models)).toEqual([
      DEFAULT_ENTRY,
      "local-answering (local, on-premises)",
      "cloud-answering (cloud, cloud)",
    ]);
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

  it("changes the answering model and the scan's model at once, without a warning", async () => {
    const { api, hub } = renderSettings({ models: fakeHubModels({ policy: "any_configured_provider" }) });
    const models = await section();

    choose("Answering model", "cloud-answering (cloud, cloud)", models);
    await waitFor(() => expect(api.state.hubModels[hub.id].answering_model).toEqual(CLOUD_ANSWERING));
    choose("Scan's model", "local-answering (local, on-premises)", models);
    await waitFor(() => expect(chosen("Scan's model", models)).toBe("local-answering (local, on-premises)"));

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(api.state.hubModels[hub.id].scan_model).toEqual({ provider: "local", name: "local-answering" });
  });

  it("warns before another embedding model, then shows the maintenance with its progress and still lets it be changed", async () => {
    const { api, hub, changeModels } = renderSettings({ models: fakeHubModels({ policy: "any_configured_provider" }) });
    const models = await section();

    choose("Embedding model", "cloud-embedding (cloud, cloud)", models);
    expect(dialog().getByText(EMBEDDING_WARNING)).toBeTruthy();
    expect(changeModels).not.toHaveBeenCalled();
    fireEvent.click(dialog().getByRole("button", { name: "Change" }));

    expect(await models.findByText(/The hub is under maintenance: 0 of 2 current versions rebuilt so far/)).toBeTruthy();
    expect(api.state.hubModels[hub.id].embedding_model).toEqual(CLOUD_EMBEDDING);
    expect((models.getByLabelText("Embedding model") as HTMLSelectElement).disabled).toBe(false);
  });

  it("warns before local only that every model not on-premises is replaced and the hub rebuilt, and shows the defaults afterwards", async () => {
    const { changeModels } = renderSettings({
      models: fakeHubModels({
        policy: "any_configured_provider",
        answering_model: CLOUD_ANSWERING,
        embedding_model: CLOUD_EMBEDDING,
        scan_model: CLOUD_ANSWERING,
      }),
    });
    const models = await section();

    choose("Model policy", "Local only", models);
    expect(
      dialog().getByText(/Every model of the hub whose provider is not on-premises becomes the installation's default/)
    ).toBeTruthy();
    expect(dialog().getByText(/takes no question until its passages are rebuilt by the default embedding model/)).toBeTruthy();
    expect(changeModels).not.toHaveBeenCalled();
    fireEvent.click(dialog().getByRole("button", { name: "Change" }));

    await waitFor(() => expect(chosen("Model policy", models)).toBe("Local only"));
    expect(chosen("Answering model", models)).toBe(DEFAULT_ENTRY);
    expect(chosen("Embedding model", models)).toBe("bge-m3 (local, on-premises)");
    expect(chosen("Scan's model", models)).toBe("local-answering (local, on-premises)");
    expect(models.getByText(/The hub is under maintenance/)).toBeTruthy();
  });

  it("does not speak of a rebuild before local only when an on-premises model indexes the hub", async () => {
    renderSettings({ models: fakeHubModels({ policy: "any_configured_provider", answering_model: CLOUD_ANSWERING }) });
    const models = await section();

    choose("Model policy", "Local only", models);

    expect(dialog().queryByText(/rebuilt/)).toBeNull();
  });

  it("never offers a switched-off provider's models, and marks a replaced model until the settings are changed", async () => {
    const replaced = { use: "answering" as const, ...CLOUD_ANSWERING };
    const { api } = renderSettings({
      models: fakeHubModels({ policy: "any_configured_provider", replaced_models: [replaced] }),
    });
    api.state.providers = [
      { name: "cloud", location: "cloud", models: [], switched_on: false, hubs: { answering: 0, scan: 0, embedding: 0 } },
    ];
    const models = await section();

    const mark = 'Replaced: "cloud-answering" of provider "cloud", whose provider was switched off.';
    expect(models.getByText(mark)).toBeTruthy();
    expect(offered("Answering model", models)).toEqual([DEFAULT_ENTRY, "local-answering (local, on-premises)"]);
    expect(offered("Embedding model", models)).toEqual(["bge-m3 (local, on-premises)"]);

    choose("Scan's model", "local-answering (local, on-premises)", models);
    await waitFor(() => expect(models.queryByText(mark)).toBeNull());
  });

  it("is read-only in an archived hub", async () => {
    renderSettings({ archived: true });
    const models = await section();

    for (const label of ["Model policy", "Answering model", "Embedding model", "Scan's model"]) {
      expect((models.getByLabelText(label) as HTMLSelectElement).disabled).toBe(true);
    }
  });
});
