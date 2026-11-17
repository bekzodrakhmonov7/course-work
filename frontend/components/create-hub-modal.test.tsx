import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { ComponentProps } from "react";
import { useAuth } from "@/components/auth-provider";
import { fakeUser, type FakeApi } from "@/lib/api/fake";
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
    expect(create).toHaveBeenCalledWith({ name: "Research", description: null, hub_administrator_id: ann.id });
    expect(onCreated).toHaveBeenCalledWith(expect.objectContaining({ name: "Research" }), ann.id);
    expect(api.state.members).toEqual([expect.objectContaining({ user_id: ann.id, role: "admin" })]);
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
