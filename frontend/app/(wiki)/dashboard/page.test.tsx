import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { fakeHub, fakeMembership, fakeUser, type FakeApi } from "@/lib/api/fake";
import { HubListProvider } from "@/components/shell";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import DashboardPage from "./page";

afterEach(() => {
  cleanup();
  localStorage.clear();
});

function renderDashboard(api: FakeApi) {
  renderWithApi(
    <HubListProvider>
      <DashboardPage />
    </HubListProvider>,
    api
  );
}

/** Create a hub called `name` through the dialog, naming the user with `userId` its hub administrator. */
async function createHub(name: string, userId: string) {
  fireEvent.click((await screen.findAllByRole("button", { name: /Create Hub/ }))[0]);
  await screen.findByRole("option", { name: /ann@example\.com/ });
  fireEvent.change(screen.getByLabelText("Hub Administrator"), { target: { value: userId } });
  fireEvent.change(screen.getByLabelText("Hub Name"), { target: { value: name } });
  fireEvent.submit(screen.getByLabelText("Hub Name").closest("form")!);
  await waitFor(() => expect(screen.queryByLabelText("Hub Name")).toBeNull());
}

describe("DashboardPage: creating a hub", () => {
  function seeded() {
    const root = fakeUser({ email: "root@example.com", full_name: "Root", role: "admin" });
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const starter = fakeHub({ name: "Starter Hub" });
    const { api } = signedInFakeApi({ currentUser: root, users: [ann], hubs: [starter] });
    api.state.members.push(fakeMembership(starter.id, root.id, "admin"));
    return { api, root, ann };
  }

  it("does not list a hub whose hub administrator is someone else", async () => {
    const { api, ann } = seeded();
    renderDashboard(api);
    await screen.findByText("Starter Hub");

    await createHub("Ann's hub", ann.id);

    expect(api.state.hubs.map((h) => h.name)).toContain("Ann's hub");
    expect(screen.queryByText("Ann's hub")).toBeNull();
    expect(screen.getByText("Starter Hub")).toBeTruthy();
  });

  it("lists a hub the creator named themselves hub administrator of", async () => {
    const { api, root } = seeded();
    renderDashboard(api);
    await screen.findByText("Starter Hub");

    await createHub("My hub", root.id);

    expect(await screen.findByText("My hub")).toBeTruthy();
  });
});
