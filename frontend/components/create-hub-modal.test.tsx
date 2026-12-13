import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { ComponentProps } from "react";
import { useAuth } from "@/components/auth-provider";
import type { ProviderPublic } from "@/lib/api";
import { fakeProvider, fakeProviderModel, fakeUser, type FakeApi } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { CreateHubModal } from "./create-hub-modal";

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const systemAdministrator = () => fakeUser({ email: "root@example.com", full_name: "Root", role: "admin" });

/** The dialog as the dashboard mounts it: below the session gate. */
function Dialog(props: Partial<ComponentProps<typeof CreateHubModal>>) {
  const { user } = useAuth();
  return user ? <CreateHubModal onClose={() => {}} onCreated={() => {}} {...props} /> : null;
}

function renderDialog(api: FakeApi, props: Partial<ComponentProps<typeof CreateHubModal>> = {}) {
  renderWithApi(<Dialog {...props} />, api);
}

const nameField = () => screen.getByLabelText("Hub Name") as HTMLInputElement;
const submitButton = () => screen.getByRole("button", { name: /Create Hub/ }) as HTMLButtonElement;
const administratorPicker = () => screen.getByLabelText("Hub Administrator") as HTMLSelectElement;
const policyPicker = () => screen.getByLabelText("Model policy") as HTMLSelectElement;

const ANY_PROVIDER_WARNING =
  "The hub's passages, its questions and the earlier exchanges of its chat sessions may be sent to the provider of each model it uses. Nobody can change the hub's model policy or its embedding model afterwards.";
/** The registered providers, as "Providers" lists them: a switched-off one's models are not offered. */
const PROVIDERS: ProviderPublic[] = [
  fakeProvider({
    name: "local",
    models: [fakeProviderModel("local-answering", "answering"), fakeProviderModel("bge-m3", "embedding")],
  }),
  fakeProvider({
    name: "cloud",
    location: "cloud",
    models: [fakeProviderModel("cloud-answering", "answering"), fakeProviderModel("cloud-embedding", "embedding")],
  }),
  fakeProvider({
    name: "gone",
    location: "cloud",
    models: [fakeProviderModel("gone-embedding", "embedding")],
    switched_on: false,
  }),
];

/** The picker once the users have loaded into it. */
async function loadedAdministratorPicker() {
  await screen.findByRole("option", { name: /root@example\.com/ });
  return administratorPicker();
}

describe("CreateHubModal", () => {
  it("cannot be submitted until a hub administrator is chosen", async () => {
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), users: [ann] });
    const create = vi.spyOn(api.hubs, "create");
    renderDialog(api);

    const picker = await loadedAdministratorPicker();
    fireEvent.change(nameField(), { target: { value: "Research" } });

    // Nobody is chosen for the user: the name alone is not enough.
    expect(picker.value).toBe("");
    expect(submitButton().disabled).toBe(true);
    fireEvent.submit(nameField().closest("form")!);
    expect(create).not.toHaveBeenCalled();

    fireEvent.change(picker, { target: { value: ann.id } });
    expect(submitButton().disabled).toBe(false);
  });

  it("sends the chosen user as the hub administrator", async () => {
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), users: [ann] });
    const create = vi.spyOn(api.hubs, "create");
    const onCreated = vi.fn();
    const onClose = vi.fn();
    renderDialog(api, { onClose, onCreated });

    fireEvent.change(await loadedAdministratorPicker(), { target: { value: ann.id } });
    fireEvent.change(nameField(), { target: { value: " Research " } });
    fireEvent.click(submitButton());

    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(create).toHaveBeenCalledWith({
      name: "Research",
      description: null,
      hub_administrator_id: ann.id,
      policy: "local_only",
    });
    expect(onCreated).toHaveBeenCalledWith(expect.objectContaining({ name: "Research" }), ann.id);
    expect(api.state.members).toEqual([expect.objectContaining({ user_id: ann.id, role: "admin" })]);
  });

  it("preselects local only and offers no embedding model under it", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), providers: PROVIDERS });
    renderDialog(api);
    await loadedAdministratorPicker();

    expect(policyPicker().value).toBe("local_only");
    expect(screen.queryByLabelText("Embedding model")).toBeNull();
    expect(screen.getByText(/indexed by the installation's default embedding model/)).toBeTruthy();
  });

  it("offers the other on-premises embedding models under local only, the default named first", async () => {
    const providers = [
      fakeProvider({
        name: "local",
        models: [
          fakeProviderModel("nomic-embed-text", "embedding"),
          fakeProviderModel("bge-m3", "embedding", { default: true }),
        ],
      }),
      ...PROVIDERS.slice(1),
    ];
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), providers });
    const create = vi.spyOn(api.hubs, "create");
    const onClose = vi.fn();
    renderDialog(api, { onClose });
    fireEvent.change(await loadedAdministratorPicker(), { target: { value: api.state.currentUser!.id } });
    fireEvent.change(nameField(), { target: { value: "Sales" } });

    const embedding = (await screen.findByLabelText("Embedding model")) as HTMLSelectElement;
    expect([...embedding.options].map((o) => o.textContent)).toEqual([
      "The installation's default: bge-m3 (local, on-premises)",
      "nomic-embed-text (local, on-premises)",
    ]);
    fireEvent.change(embedding, { target: { value: embedding.options[1].value } });
    fireEvent.click(submitButton());

    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(create).toHaveBeenCalledWith(
      expect.objectContaining({ policy: "local_only", embedding_model: { provider: "local", name: "nomic-embed-text" } })
    );
  });

  it("warns before any configured provider, and only once it is confirmed offers the registered embedding models", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), providers: PROVIDERS });
    const create = vi.spyOn(api.hubs, "create");
    const onClose = vi.fn();
    renderDialog(api, { onClose });
    fireEvent.change(await loadedAdministratorPicker(), { target: { value: api.state.currentUser!.id } });
    fireEvent.change(nameField(), { target: { value: "Sales" } });

    fireEvent.change(policyPicker(), { target: { value: "any_configured_provider" } });
    expect(screen.getByText(ANY_PROVIDER_WARNING)).toBeTruthy();
    expect(screen.queryByLabelText("Embedding model")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Keep local only" }));
    expect(policyPicker().value).toBe("local_only");
    expect(screen.queryByText(ANY_PROVIDER_WARNING)).toBeNull();

    fireEvent.change(policyPicker(), { target: { value: "any_configured_provider" } });
    fireEvent.click(screen.getByRole("button", { name: "Allow any configured provider" }));
    expect(policyPicker().value).toBe("any_configured_provider");
    const embedding = (await screen.findByLabelText("Embedding model")) as HTMLSelectElement;
    // The default is listed once.
    expect([...embedding.options].map((o) => o.textContent)).toEqual([
      "The installation's default: bge-m3 (local, on-premises)",
      "cloud-embedding (cloud, cloud)",
    ]);
    fireEvent.change(embedding, { target: { value: embedding.options[1].value } });
    fireEvent.click(submitButton());

    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(create).toHaveBeenCalledWith(
      expect.objectContaining({
        policy: "any_configured_provider",
        embedding_model: { provider: "cloud", name: "cloud-embedding" },
      })
    );
    const [created] = api.state.hubs;
    expect((await api.hubs.directory())[0]).toMatchObject({
      id: created.id,
      policy: "any_configured_provider",
      embedding_model: { provider: "cloud", name: "cloud-embedding" },
    });
  });

  it("offers the creator and every other active user, and no deactivated one", async () => {
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const gone = fakeUser({ email: "gone@example.com", full_name: "Gone", is_active: false });
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), users: [ann, gone] });
    renderDialog(api);

    const options = within(await loadedAdministratorPicker()).getAllByRole("option") as HTMLOptionElement[];

    expect(options.filter((o) => !o.disabled).map((o) => o.textContent)).toEqual([
      "Root (root@example.com)",
      "Ann (ann@example.com)",
    ]);
  });
});
