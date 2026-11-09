import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { Select, type SelectOption } from "./select";

afterEach(cleanup);

const ROLES: SelectOption[] = [
  { value: "user", label: "User" },
  { value: "admin", label: "Admin (superadmin only)", disabled: true },
  { value: "superadmin", label: "Superadmin" },
];

describe("Select", () => {
  it("associates the label with the control", () => {
    render(<Select label="Role" options={ROLES} defaultValue="user" />);
    const select = screen.getByLabelText("Role");
    expect(select.tagName).toBe("SELECT");
  });

  it("derives the control id from the label unless one is given", () => {
    render(<Select label="Global role" options={ROLES} defaultValue="user" />);
    expect(screen.getByLabelText("Global role").id).toBe("global-role");
    cleanup();
    render(<Select id="picker" label="Global role" options={ROLES} defaultValue="user" />);
    expect(screen.getByLabelText("Global role").id).toBe("picker");
  });

  it("renders a disabled option so it cannot be chosen", () => {
    render(<Select label="Role" options={ROLES} defaultValue="user" />);
    const admin = screen.getByRole("option", { name: "Admin (superadmin only)" }) as HTMLOptionElement;
    expect(admin.disabled).toBe(true);
    expect((screen.getByRole("option", { name: "User" }) as HTMLOptionElement).disabled).toBe(false);
  });

  it("shows the hint and names it as the control's description", () => {
    render(
      <Select label="Role" options={ROLES} defaultValue="user" hint="Only superadmin can assign elevated roles." />
    );
    const select = screen.getByLabelText("Role");
    const hint = screen.getByText("Only superadmin can assign elevated roles.");
    expect(select.getAttribute("aria-describedby")).toBe(hint.id);
    expect(hint.id).toBeTruthy();
  });

  it("an error replaces the hint and marks the control invalid", () => {
    render(<Select label="Role" options={ROLES} defaultValue="user" hint="Hint" error="Pick a role" />);
    const select = screen.getByLabelText("Role");
    expect(screen.getByRole("alert").textContent).toBe("Pick a role");
    expect(screen.queryByText("Hint")).toBeNull();
    expect(select.getAttribute("aria-invalid")).toBe("true");
    expect(select.getAttribute("aria-describedby")).toBe(screen.getByRole("alert").id);
  });

  it("renders the placeholder as a disabled empty option", () => {
    render(<Select label="User" placeholder="Select a user" options={ROLES} defaultValue="" />);
    const placeholder = screen.getByRole("option", { name: "Select a user" }) as HTMLOptionElement;
    expect(placeholder.value).toBe("");
    expect(placeholder.disabled).toBe(true);
  });
});
