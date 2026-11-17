import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, within } from "@testing-library/react";
import { ApiError, type HubRole, type UserPublic } from "@/lib/api";
import { fakeHub, fakeUser, type FakeApi } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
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

    renderWithApi(<HubDirectoryPage />, api);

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

    renderWithApi(<HubDirectoryPage />, api);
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

    renderWithApi(<HubDirectoryPage />, api);

    expect(await screen.findByText("Administrator access required")).toBeTruthy();
    expect(screen.queryByText("Research")).toBeNull();
  });

  it("sends a user with the global role user away without asking for the hub directory", async () => {
    const { api } = signedInFakeApi({ hubs: [fakeHub({ name: "Research" })] });
    const directory = vi.spyOn(api.hubs, "directory");

    renderWithApi(<HubDirectoryPage />, api);

    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith("/dashboard"));
    expect(directory).not.toHaveBeenCalled();
    expect(screen.queryByText("Research")).toBeNull();
  });
});
