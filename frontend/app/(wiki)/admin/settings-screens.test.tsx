import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { ComponentType } from "react";
import { ApiError } from "@/lib/api/errors";
import { fakeUser } from "@/lib/api/fake";
import { ADMIN_SCREENS } from "@/lib/screens";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import nextConfig from "@/next.config";
import AssistantSettingsPage from "./assistant-settings/page";
import ContentSettingsPage from "./content-settings/page";
import MailSettingsPage from "./mail-settings/page";
import SignInSettingsPage from "./sign-in-settings/page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

/** The screens of wiki-wide settings, by their segment. */
const SCREENS: Record<string, ComponentType> = {
  "sign-in-settings": SignInSettingsPage,
  "mail-settings": MailSettingsPage,
  "content-settings": ContentSettingsPage,
  "assistant-settings": AssistantSettingsPage,
};

function render(Screen: ComponentType) {
  const { api } = signedInFakeApi({ currentUser: fakeUser({ email: "root@example.com", role: "admin" }) });
  renderWithApi(<Screen />, api);
  return api;
}

describe("the screens of wiki-wide settings", () => {
  it("are the screens of the sidebar's Settings", () => {
    expect(ADMIN_SCREENS.filter((s) => s.group === "Settings").map((s) => s.segment)).toEqual(Object.keys(SCREENS));
  });

  it.each(Object.entries(SCREENS))("%s links to each of its sections, and each shows its card", async (_, Screen) => {
    render(Screen);

    const rail = await screen.findByRole("navigation", { name: "On this page" });
    const links = within(rail).getAllByRole("link");
    for (const link of links) {
      const section = document.getElementById(link.getAttribute("href")!.slice(1))!;
      expect(section.tagName).toBe("SECTION");
      expect(within(section).getByRole("heading", { level: 2 }).textContent).toBe(link.textContent);
    }
    // Each card, once read, says what is in effect; none offers Save before a change.
    await waitFor(() => expect(screen.getAllByText("In effect:")).toHaveLength(links.length));
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(within(rail).getByRole("status").textContent).toBe("Everything on this page is saved.");
  });

  it("marks on the rail each section with a change not saved, and says how many there are", async () => {
    render(SignInSettingsPage);
    const rail = await screen.findByRole("navigation", { name: "On this page" });
    const said = () => within(rail).getByRole("status").textContent;
    const link = (title: string) => within(rail).getByRole("link", { name: new RegExp(`^${title}`) });

    fireEvent.change(await screen.findByLabelText("Shortest password"), { target: { value: "16" } });
    expect(said()).toBe("Unsaved changes in 1 section.");
    expect(link("Password rule").textContent).toBe("Password rule, unsaved changes");
    expect(link("Sessions").textContent).toBe("Sessions");

    fireEvent.change(await screen.findByLabelText("Counted within"), { target: { value: "30" } });
    expect(said()).toBe("Unsaved changes in 2 sections.");

    fireEvent.click(within(screen.getByRole("region", { name: "Password rule" })).getByRole("button", { name: "Discard" }));
    expect(said()).toBe("Unsaved changes in 1 section.");
    expect(link("Password rule").textContent).toBe("Password rule");

    fireEvent.click(within(screen.getByRole("region", { name: "Lockout" })).getByRole("button", { name: "Save" }));
    await waitFor(() => expect(said()).toBe("Everything on this page is saved."));
  });

  it("shows the other sections of a screen when one fails to load", async () => {
    const api = signedInFakeApi({ currentUser: fakeUser({ role: "admin" }) }).api;
    api.refuse("lockout.get", new ApiError("The lockout could not be read.", 500));
    renderWithApi(<SignInSettingsPage />, api);

    const lockout = await screen.findByRole("region", { name: "Lockout" });
    expect(await within(lockout).findByText("The lockout could not be read.")).toBeTruthy();
    await waitFor(() => expect(screen.getAllByText("In effect:")).toHaveLength(4));
    expect(within(lockout).queryByText("In effect:")).toBeNull();
  });

  it("leads the address of each screen a setting had before to the section that holds it now", async () => {
    const redirects = await nextConfig.redirects!();
    expect(redirects).toHaveLength(14);

    for (const { source, destination, permanent } of redirects) {
      expect(permanent).toBe(false);
      // An old address is no screen of its own any more, so nothing is hidden behind its redirect.
      expect(ADMIN_SCREENS.map((s) => `/admin/${s.segment}`)).not.toContain(source);
      const [path, anchor] = destination.split("#");
      const Screen = SCREENS[path.replace("/admin/", "")];
      render(Screen);
      await waitFor(() => expect(document.getElementById(anchor)?.tagName).toBe("SECTION"));
      cleanup();
    }
  });
});
