import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { Select, type SelectOption } from "./select";

afterEach(cleanup);

const SIZES: SelectOption[] = [
  { value: "small", label: "Small" },
  { value: "medium", label: "Medium (sold out)", disabled: true },
  { value: "large", label: "Large" },
];

describe("Select", () => {
  it("associates the label with the control", () => {
    render(<Select label="Size" options={SIZES} defaultValue="small" />);
    const select = screen.getByLabelText("Size");
    expect(select.tagName).toBe("SELECT");
  });

  it("derives the control id from the label unless one is given", () => {
    render(<Select label="Shirt size" options={SIZES} defaultValue="small" />);
    expect(screen.getByLabelText("Shirt size").id).toBe("shirt-size");
    cleanup();
    render(<Select id="picker" label="Shirt size" options={SIZES} defaultValue="small" />);
    expect(screen.getByLabelText("Shirt size").id).toBe("picker");
  });

  it("renders a disabled option so it cannot be chosen", () => {
    render(<Select label="Size" options={SIZES} defaultValue="small" />);
    const medium = screen.getByRole("option", { name: "Medium (sold out)" }) as HTMLOptionElement;
    expect(medium.disabled).toBe(true);
    expect((screen.getByRole("option", { name: "Small" }) as HTMLOptionElement).disabled).toBe(false);
  });

  it("shows the hint and names it as the control's description", () => {
    render(<Select label="Size" options={SIZES} defaultValue="small" hint="Sizes run large." />);
    const select = screen.getByLabelText("Size");
    const hint = screen.getByText("Sizes run large.");
    expect(select.getAttribute("aria-describedby")).toBe(hint.id);
    expect(hint.id).toBeTruthy();
  });

  it("an error replaces the hint and marks the control invalid", () => {
    render(<Select label="Size" options={SIZES} defaultValue="small" hint="Hint" error="Pick a size" />);
    const select = screen.getByLabelText("Size");
    expect(screen.getByRole("alert").textContent).toBe("Pick a size");
    expect(screen.queryByText("Hint")).toBeNull();
    expect(select.getAttribute("aria-invalid")).toBe("true");
    expect(select.getAttribute("aria-describedby")).toBe(screen.getByRole("alert").id);
  });

  it("renders the placeholder as a disabled empty option", () => {
    render(<Select label="Size" placeholder="Select a size" options={SIZES} defaultValue="" />);
    const placeholder = screen.getByRole("option", { name: "Select a size" }) as HTMLOptionElement;
    expect(placeholder.value).toBe("");
    expect(placeholder.disabled).toBe(true);
  });
});
