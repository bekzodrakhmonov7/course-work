import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import AdminUsersPage from "./page";

// The page only redirects through the router; nothing here navigates.
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const superadmin = () => fakeUser({ email: "root@example.com", full_name: "Root", role: "superadmin" });

describe("AdminUsersPage", () => {
  it("renders every user from the API as a table row", async () => {
    const { api } = signedInFakeApi({
      currentUser: superadmin(),
      users: [fakeUser({ email: "ann@example.com", full_name: "Ann" }), fakeUser({ email: "bob@example.com", full_name: "Bob" })],
    });

    renderWithApi(<AdminUsersPage />, api);

    expect(await screen.findByText("ann@example.com")).toBeTruthy();
    expect(screen.getByText("bob@example.com")).toBeTruthy();
    expect(screen.getByText("root@example.com")).toBeTruthy();
    expect(screen.getAllByTitle("Edit user")).toHaveLength(3);
  });

  it("shows the error banner when the user list cannot be loaded", async () => {
    const { api } = signedInFakeApi({ currentUser: superadmin() });
    api.users.list = async () => {
      throw new ApiError("Permission denied", 403);
    };

    renderWithApi(<AdminUsersPage />, api);

    expect(await screen.findByText("Permission denied")).toBeTruthy();
    expect(screen.queryByTitle("Edit user")).toBeNull();
  });

  it("puts a user created through the modal at the top of the table without reloading", async () => {
    const { api } = signedInFakeApi({
      currentUser: superadmin(),
      users: [fakeUser({ email: "ann@example.com", full_name: "Ann" })],
    });
    let listCalls = 0;
    const list = api.users.list;
    api.users.list = async () => {
      listCalls++;
      return list();
    };

    renderWithApi(<AdminUsersPage />, api);
    await screen.findByText("ann@example.com");

    fireEvent.click(screen.getByRole("button", { name: /create user/i }));
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "new@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "a-long-enough-password" } });
    const submit = screen.getAllByRole("button", { name: "Create User" }).find((b) => b.getAttribute("type") === "submit");
    fireEvent.click(submit!);

    await waitFor(() => expect(screen.getByText("new@example.com")).toBeTruthy());
    const emails = screen.getAllByRole("row").slice(1).map((row) => row.querySelectorAll("td")[1]?.textContent);
    expect(emails[0]).toBe("new@example.com");
    expect(listCalls).toBe(1);
  });
});
