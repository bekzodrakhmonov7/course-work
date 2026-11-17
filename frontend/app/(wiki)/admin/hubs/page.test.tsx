import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { ApiError, type HubRole, type UserPublic } from "@/lib/api";
import { fakeHub, fakeUser, type FakeApi } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { HubListProvider } from "@/components/shell/hub-list-provider";
import HubDirectoryPage from "./page";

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

const systemAdministrator = () => fakeUser({ email: "root@example.com", full_name: "Root", role: "admin" });

const NO_ADMINISTRATOR = "No active hub administrator";

function addMember(api: FakeApi, hubId: string, user: UserPublic, role: HubRole) {
  api.state.members.push({ hub_id: hubId, user_id: user.id, role, created_at: "", updated_at: "" });
}

/** The page inside the list of the signed-in user's hubs, which the sidebar and the dashboard read. */
function renderPage(api: FakeApi) {
  return renderWithApi(
    <HubListProvider>
      <HubDirectoryPage />
    </HubListProvider>,
    api
  );
}

const NAME_ACTION = "Name hub administrator";

/** Open the dialog from the hub's row, pick `user` and submit. */
async function nameHubAdministrator(hubName: string, user: UserPublic) {
  fireEvent.click(within(await rowOf(hubName)).getByRole("button", { name: NAME_ACTION }));
  fireEvent.change(await screen.findByLabelText("User"), { target: { value: user.id } });
  fireEvent.click(screen.getByRole("button", { name: "Name" }));
}

/** The table row that shows the hub called `name`. */
async function rowOf(name: string) {
  return (await screen.findByText(name)).closest("tr")!;
}

describe("HubDirectoryPage", () => {
  it("lists every hub with its name, description and hub administrator, and marks the hubs without an active one", async () => {
    const led = fakeHub({ name: "Research", description: "Lab notes" });
    const abandoned = fakeHub({ name: "Archive", description: "Old projects" });
    const empty = fakeHub({ name: "Sandbox", description: null });
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const gone = fakeUser({ email: "gone@example.com", full_name: "Gone", is_active: false });
    const { api } = signedInFakeApi({
      currentUser: systemAdministrator(),
      users: [ann, gone],
      hubs: [led, abandoned, empty],
    });
    addMember(api, led.id, ann, "admin");
    // A deactivated hub administrator and an active editor: no active hub administrator.
    addMember(api, abandoned.id, gone, "admin");
    addMember(api, abandoned.id, ann, "editor");

    renderPage(api);

    const header = (await screen.findAllByRole("columnheader")).map((th) => th.textContent);
    expect(header).toEqual(["Name", "Description", "Hub administrator"]);

    const ledRow = await rowOf("Research");
    expect(within(ledRow).getByText("Lab notes")).toBeTruthy();
    expect(within(ledRow).getByText("Active")).toBeTruthy();
    expect(within(ledRow).queryByText(NO_ADMINISTRATOR)).toBeNull();

    const abandonedRow = await rowOf("Archive");
    expect(within(abandonedRow).getByText("Old projects")).toBeTruthy();
    expect(within(abandonedRow).getByText(NO_ADMINISTRATOR)).toBeTruthy();

    expect(within(await rowOf("Sandbox")).getByText(NO_ADMINISTRATOR)).toBeTruthy();
    expect(screen.getAllByText(NO_ADMINISTRATOR)).toHaveLength(2);
  });

  it("shows nothing of who the members are and links into no hub", async () => {
    const hub = fakeHub({ name: "Research" });
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), users: [ann], hubs: [hub] });
    addMember(api, hub.id, ann, "admin");

    renderPage(api);
    await rowOf("Research");

    expect(screen.queryByText(/ann/i)).toBeNull();
    const links = screen.queryAllByRole("link").map((a) => a.getAttribute("href") ?? "");
    expect(links.filter((href) => href.startsWith("/hubs"))).toEqual([]);
  });

  it("shows the error banner when the hub directory cannot be loaded", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), hubs: [fakeHub({ name: "Research" })] });
    api.hubs.directory = async () => {
      throw new ApiError("Administrator access required", 403);
    };

    renderPage(api);

    expect(await screen.findByText("Administrator access required")).toBeTruthy();
    expect(screen.queryByText("Research")).toBeNull();
  });

  it("sends a user with the global role user away without asking for the hub directory", async () => {
    const { api } = signedInFakeApi({ hubs: [fakeHub({ name: "Research" })] });
    const directory = vi.spyOn(api.hubs, "directory");

    renderPage(api);

    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    expect(directory).not.toHaveBeenCalled();
    expect(screen.queryByText("Research")).toBeNull();
  });

  it("offers naming a hub administrator only for a hub without an active one", async () => {
    const led = fakeHub({ name: "Research" });
    const abandoned = fakeHub({ name: "Archive" });
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const gone = fakeUser({ email: "gone@example.com", full_name: "Gone", is_active: false });
    const { api } = signedInFakeApi({
      currentUser: systemAdministrator(),
      users: [ann, gone],
      hubs: [led, abandoned],
    });
    addMember(api, led.id, ann, "admin");
    addMember(api, abandoned.id, gone, "admin");

    renderPage(api);

    expect(within(await rowOf("Archive")).getByRole("button", { name: NAME_ACTION })).toBeTruthy();
    expect(within(await rowOf("Research")).queryByRole("button", { name: NAME_ACTION })).toBeNull();
    expect(screen.getAllByRole("button", { name: NAME_ACTION })).toHaveLength(1);
  });

  it("names the chosen user hub administrator; the hub then has one and the action is gone", async () => {
    const abandoned = fakeHub({ name: "Archive" });
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const gone = fakeUser({ email: "gone@example.com", full_name: "Gone", is_active: false });
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), users: [ann, gone], hubs: [abandoned] });
    addMember(api, abandoned.id, gone, "admin");
    // Ann is already a member with a lower hub role; it is raised.
    addMember(api, abandoned.id, ann, "viewer");
    renderPage(api);

    await nameHubAdministrator("Archive", ann);

    await waitFor(async () => expect(within(await rowOf("Archive")).getByText("Active")).toBeTruthy());
    expect(screen.queryByText(NO_ADMINISTRATOR)).toBeNull();
    expect(screen.queryByRole("button", { name: NAME_ACTION })).toBeNull();
    expect(screen.queryByLabelText("User")).toBeNull();
    expect(api.state.members.filter((m) => m.hub_id === abandoned.id)).toMatchObject([
      { user_id: gone.id, role: "admin" },
      { user_id: ann.id, role: "admin" },
    ]);
  });

  it("offers every active user, the system administrator included, and no deactivated one", async () => {
    const abandoned = fakeHub({ name: "Archive" });
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const gone = fakeUser({ email: "gone@example.com", full_name: "Gone", is_active: false });
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), users: [ann, gone], hubs: [abandoned] });
    renderPage(api);

    fireEvent.click(within(await rowOf("Archive")).getByRole("button", { name: NAME_ACTION }));

    const picker = await screen.findByLabelText("User");
    await waitFor(() =>
      expect(within(picker).getAllByRole("option").map((o) => o.textContent)).toEqual([
        "Select a user",
        "Root (root@example.com)",
        "Ann (ann@example.com)",
      ])
    );
    // Nobody is chosen yet, so there is nothing to submit.
    expect((screen.getByRole("button", { name: "Name" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("reloads the system administrator's own list of hubs when they name themselves", async () => {
    const abandoned = fakeHub({ name: "Archive" });
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const { api, user } = signedInFakeApi({ currentUser: systemAdministrator(), users: [ann], hubs: [abandoned] });
    const myHubs = vi.spyOn(api.hubs, "list");
    renderPage(api);
    await rowOf("Archive");
    await waitFor(() => expect(myHubs).toHaveBeenCalledTimes(1));

    await nameHubAdministrator("Archive", user);

    await waitFor(async () => expect(within(await rowOf("Archive")).getByText("Active")).toBeTruthy());
    expect(myHubs).toHaveBeenCalledTimes(2);
    expect(api.state.members.filter((m) => m.hub_id === abandoned.id)).toMatchObject([{ user_id: user.id, role: "admin" }]);
  });

  it("leaves the list of the system administrator's hubs alone when they name someone else", async () => {
    const abandoned = fakeHub({ name: "Archive" });
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), users: [ann], hubs: [abandoned] });
    const myHubs = vi.spyOn(api.hubs, "list");
    renderPage(api);

    await nameHubAdministrator("Archive", ann);

    await waitFor(async () => expect(within(await rowOf("Archive")).getByText("Active")).toBeTruthy());
    expect(myHubs).toHaveBeenCalledTimes(1);
  });

  it("shows the refusal in the dialog when the hub got a hub administrator in the meantime, and then the hub as it is", async () => {
    const abandoned = fakeHub({ name: "Archive" });
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const bob = fakeUser({ email: "bob@example.com", full_name: "Bob" });
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), users: [ann, bob], hubs: [abandoned] });
    renderPage(api);
    await rowOf("Archive");
    // Another system administrator names Bob after this page was loaded.
    addMember(api, abandoned.id, bob, "admin");

    await nameHubAdministrator("Archive", ann);

    expect(await screen.findByText(/already has an active hub administrator/i)).toBeTruthy();
    expect(screen.getByLabelText("User")).toBeTruthy();
    expect(api.state.members.filter((m) => m.hub_id === abandoned.id)).toMatchObject([{ user_id: bob.id, role: "admin" }]);
    await waitFor(async () => expect(within(await rowOf("Archive")).getByText("Active")).toBeTruthy());
  });
});
