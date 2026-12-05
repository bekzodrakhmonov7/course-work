import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { ApiError, type HubRole, type UserPublic } from "@/lib/api";
import { fakeHub, fakeHubModels, fakeMembership, fakeUser, type FakeApi } from "@/lib/api/fake";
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
  api.state.members.push(fakeMembership(hubId, user.id, role));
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
    const abandoned = fakeHub({ name: "Legacy", description: "Old projects", has_active_hub_administrator: false });
    const empty = fakeHub({ name: "Sandbox", description: null, has_active_hub_administrator: false });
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
    expect(header).toEqual(["Name", "Description", "Model policy", "Embedding model", "Hub administrator", "Archived"]);

    const ledRow = await rowOf("Research");
    expect(within(ledRow).getByText("Lab notes")).toBeTruthy();
    expect(within(ledRow).getByText("Active")).toBeTruthy();
    expect(within(ledRow).queryByText(NO_ADMINISTRATOR)).toBeNull();

    const abandonedRow = await rowOf("Legacy");
    expect(within(abandonedRow).getByText("Old projects")).toBeTruthy();
    expect(within(abandonedRow).getByText(NO_ADMINISTRATOR)).toBeTruthy();

    expect(within(await rowOf("Sandbox")).getByText(NO_ADMINISTRATOR)).toBeTruthy();
    expect(screen.getAllByText(NO_ADMINISTRATOR)).toHaveLength(2);
  });

  it("shows each hub's model policy and embedding model", async () => {
    const local = fakeHub({ name: "Research" });
    const cloud = fakeHub({ name: "Sales" });
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), hubs: [local, cloud] });
    api.state.hubModels[cloud.id] = fakeHubModels({
      policy: "any_configured_provider",
      embedding_model: { provider: "cloud", name: "cloud-embedding" },
    });

    renderPage(api);

    const localRow = within(await rowOf("Research"));
    expect(localRow.getByText("Local only")).toBeTruthy();
    expect(localRow.getByText("bge-m3 (local)")).toBeTruthy();
    const cloudRow = within(await rowOf("Sales"));
    expect(cloudRow.getByText("Any configured provider")).toBeTruthy();
    expect(cloudRow.getByText("cloud-embedding (cloud)")).toBeTruthy();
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
    const abandoned = fakeHub({ name: "Legacy", has_active_hub_administrator: false });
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

    expect(within(await rowOf("Legacy")).getByRole("button", { name: NAME_ACTION })).toBeTruthy();
    expect(within(await rowOf("Research")).queryByRole("button", { name: NAME_ACTION })).toBeNull();
    expect(screen.getAllByRole("button", { name: NAME_ACTION })).toHaveLength(1);
  });

  it("names the chosen user hub administrator; the hub then has one and the action is gone", async () => {
    const abandoned = fakeHub({ name: "Legacy", has_active_hub_administrator: false });
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const gone = fakeUser({ email: "gone@example.com", full_name: "Gone", is_active: false });
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), users: [ann, gone], hubs: [abandoned] });
    addMember(api, abandoned.id, gone, "admin");
    // Ann is already a member with a lower hub role; it is raised.
    addMember(api, abandoned.id, ann, "viewer");
    renderPage(api);

    await nameHubAdministrator("Legacy", ann);

    await waitFor(async () => expect(within(await rowOf("Legacy")).getByText("Active")).toBeTruthy());
    expect(screen.queryByText(NO_ADMINISTRATOR)).toBeNull();
    expect(screen.queryByRole("button", { name: NAME_ACTION })).toBeNull();
    expect(screen.queryByLabelText("User")).toBeNull();
    expect(api.state.members.filter((m) => m.hub_id === abandoned.id)).toMatchObject([
      { user_id: gone.id, role: "admin" },
      { user_id: ann.id, role: "admin" },
    ]);
  });

  it("offers every active user, the system administrator included, and no deactivated one", async () => {
    const abandoned = fakeHub({ name: "Legacy", has_active_hub_administrator: false });
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const gone = fakeUser({ email: "gone@example.com", full_name: "Gone", is_active: false });
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), users: [ann, gone], hubs: [abandoned] });
    renderPage(api);

    fireEvent.click(within(await rowOf("Legacy")).getByRole("button", { name: NAME_ACTION }));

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
    const abandoned = fakeHub({ name: "Legacy", has_active_hub_administrator: false });
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const { api, user } = signedInFakeApi({ currentUser: systemAdministrator(), users: [ann], hubs: [abandoned] });
    const myHubs = vi.spyOn(api.hubs, "list");
    renderPage(api);
    await rowOf("Legacy");
    await waitFor(() => expect(myHubs).toHaveBeenCalledTimes(1));

    await nameHubAdministrator("Legacy", user);

    await waitFor(async () => expect(within(await rowOf("Legacy")).getByText("Active")).toBeTruthy());
    expect(myHubs).toHaveBeenCalledTimes(2);
    expect(api.state.members.filter((m) => m.hub_id === abandoned.id)).toMatchObject([{ user_id: user.id, role: "admin" }]);
  });

  it("leaves the list of the system administrator's hubs alone when they name someone else", async () => {
    const abandoned = fakeHub({ name: "Legacy", has_active_hub_administrator: false });
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), users: [ann], hubs: [abandoned] });
    const myHubs = vi.spyOn(api.hubs, "list");
    renderPage(api);

    await nameHubAdministrator("Legacy", ann);

    await waitFor(async () => expect(within(await rowOf("Legacy")).getByText("Active")).toBeTruthy());
    expect(myHubs).toHaveBeenCalledTimes(1);
  });

  it("shows the refusal in the dialog when the hub got a hub administrator in the meantime, and then the hub as it is", async () => {
    const abandoned = fakeHub({ name: "Legacy", has_active_hub_administrator: false });
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const bob = fakeUser({ email: "bob@example.com", full_name: "Bob" });
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), users: [ann, bob], hubs: [abandoned] });
    renderPage(api);
    await rowOf("Legacy");
    // Another system administrator names Bob after this page was loaded.
    addMember(api, abandoned.id, bob, "admin");
    abandoned.has_active_hub_administrator = true;
    api.refuse(
      "hubs.nameHubAdministrator",
      new ApiError(
        "This hub already has an active hub administrator. Hub roles in it are given by its hub administrators.",
        409
      )
    );

    await nameHubAdministrator("Legacy", ann);

    expect(await screen.findByText(/already has an active hub administrator/i)).toBeTruthy();
    expect(screen.getByLabelText("User")).toBeTruthy();
    expect(api.state.members.filter((m) => m.hub_id === abandoned.id)).toMatchObject([{ user_id: bob.id, role: "admin" }]);
    await waitFor(async () => expect(within(await rowOf("Legacy")).getByText("Active")).toBeTruthy());
  });
});

describe("HubDirectoryPage: archiving a hub and bringing it back", () => {
  const ARCHIVE = "Archive";
  const BRING_BACK = "Bring back";

  /** The hub "Research", which Ann administers and the signed-in system administrator is not a member of. */
  function seeded({ archived = false } = {}) {
    const hub = fakeHub({
      name: "Research",
      archived_at: archived ? "2026-11-17T09:30:00Z" : null,
      archived_by_name: archived ? "Olga" : null,
    });
    const ann = fakeUser({ email: "ann@example.com", full_name: "Ann" });
    const { api } = signedInFakeApi({ currentUser: systemAdministrator(), users: [ann], hubs: [hub] });
    addMember(api, hub.id, ann, "admin");
    return { api, hub };
  }

  /** Press the action in the hub's row; the confirmation opens. */
  async function press(action: string, hubName: string) {
    fireEvent.click(within(await rowOf(hubName)).getByRole("button", { name: action }));
    return screen.getByRole("dialog");
  }

  it("says for every hub whether it is archived, with who archived it and when, and offers the one act that fits", async () => {
    const { api } = seeded({ archived: true });
    api.state.hubs.push(fakeHub({ name: "Sandbox" }));

    renderPage(api);

    const archivedRow = await rowOf("Research");
    expect(within(archivedRow).getByText("Archived")).toBeTruthy();
    expect(archivedRow.textContent).toMatch(/by Olga on .*2026/);
    expect(within(archivedRow).getByRole("button", { name: BRING_BACK })).toBeTruthy();
    expect(within(archivedRow).queryByRole("button", { name: ARCHIVE })).toBeNull();

    const row = await rowOf("Sandbox");
    expect(within(row).getByText("Not archived")).toBeTruthy();
    expect(row.textContent).not.toMatch(/ by /);
    expect(within(row).getByRole("button", { name: ARCHIVE })).toBeTruthy();
    expect(within(row).queryByRole("button", { name: BRING_BACK })).toBeNull();
  });

  it("says when a hub was archived even if who archived it is no longer known", async () => {
    const { api, hub } = seeded({ archived: true });
    hub.archived_by_name = null;

    renderPage(api);

    const row = await rowOf("Research");
    expect(row.textContent).toMatch(/Archived on .*2026/);
    expect(row.textContent).not.toMatch(/ by /);
  });

  it("archives a hub only after a confirmation that asks for no typing", async () => {
    const { api, hub } = seeded();
    renderPage(api);

    const dialog = await press(ARCHIVE, "Research");

    expect(within(dialog).getByText(/Archive Research\?/)).toBeTruthy();
    expect(within(dialog).queryByRole("textbox")).toBeNull();
    expect(hub.archived_at).toBeNull();

    fireEvent.click(within(dialog).getByRole("button", { name: ARCHIVE }));

    await waitFor(async () => expect(within(await rowOf("Research")).getByText("Archived")).toBeTruthy());
    expect((await rowOf("Research")).textContent).toContain("by Root on");
    expect(within(await rowOf("Research")).getByRole("button", { name: BRING_BACK })).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(hub.archived_at).not.toBeNull();
  });

  it("leaves the hub as it is when the confirmation is cancelled", async () => {
    const { api, hub } = seeded();
    renderPage(api);

    const dialog = await press(ARCHIVE, "Research");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(within(await rowOf("Research")).getByText("Not archived")).toBeTruthy();
    expect(hub.archived_at).toBeNull();
  });

  it("brings back a hub another system administrator archived, after a confirmation", async () => {
    const { api, hub } = seeded({ archived: true });
    renderPage(api);

    const dialog = await press(BRING_BACK, "Research");

    expect(within(dialog).getByText(/Bring Research back\?/)).toBeTruthy();
    expect(within(dialog).queryByRole("textbox")).toBeNull();
    expect(hub.archived_at).not.toBeNull();

    fireEvent.click(within(dialog).getByRole("button", { name: BRING_BACK }));

    await waitFor(async () => expect(within(await rowOf("Research")).getByText("Not archived")).toBeTruthy());
    expect(within(await rowOf("Research")).getByRole("button", { name: ARCHIVE })).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(hub.archived_at).toBeNull();
  });

  it("shows the refusal in the dialog when the hub was archived in the meantime, and then the hub as it is", async () => {
    const { api, hub } = seeded();
    renderPage(api);
    const dialog = await press(ARCHIVE, "Research");
    // Another system administrator archives the hub after this page was loaded.
    hub.archived_at = "2026-11-17T09:30:00Z";
    api.refuse("hubs.archive", new ApiError("This hub is already archived.", 409));

    fireEvent.click(within(dialog).getByRole("button", { name: ARCHIVE }));

    expect(await screen.findByText("This hub is already archived.")).toBeTruthy();
    await waitFor(async () => expect(within(await rowOf("Research")).getByText("Archived")).toBeTruthy());
  });

  it("reloads the system administrator's own list of hubs, which marks an archived hub", async () => {
    const { api } = seeded();
    const myHubs = vi.spyOn(api.hubs, "list");
    renderPage(api);
    await rowOf("Research");
    await waitFor(() => expect(myHubs).toHaveBeenCalledTimes(1));

    fireEvent.click(within(await press(ARCHIVE, "Research")).getByRole("button", { name: ARCHIVE }));

    await waitFor(async () => expect(within(await rowOf("Research")).getByText("Archived")).toBeTruthy());
    expect(myHubs).toHaveBeenCalledTimes(2);
  });
});
