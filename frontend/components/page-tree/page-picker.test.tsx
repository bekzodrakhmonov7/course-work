import "@/test/dialog-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ApiError } from "@/lib/api";
import { fakePage } from "@/lib/api/fake";
import { PagePicker, type PagePickerProps } from "./page-picker";

afterEach(cleanup);

/** Guides > Backend > Migrations, and Roadmap at the top. */
const pages = [
  fakePage({ id: "migrations", title: "Migrations", parent_id: "backend" }),
  fakePage({ id: "roadmap", title: "Roadmap" }),
  fakePage({ id: "guides", title: "Guides" }),
  fakePage({ id: "backend", title: "Backend", parent_id: "guides" }),
];

function renderPicker(props: Partial<PagePickerProps> = {}) {
  const onPick = props.onPick ?? vi.fn();
  const onClose = props.onClose ?? vi.fn();
  render(<PagePicker title="Choose a place" pages={pages} current={null} {...props} onPick={onPick} onClose={onClose} />);
  return { onPick, onClose, dialog: screen.getByRole("dialog", { name: "Choose a place" }) };
}

/** The places offered, in the order shown, as their labels read. */
const places = (dialog: HTMLElement) => within(dialog).getAllByRole("radio").map((r) => r.closest("label")!.textContent);

const choose = () => fireEvent.click(screen.getByRole("button", { name: "Choose" }));

describe("PagePicker", () => {
  it("offers the top of the hub first, then the hub's tree, with the current place marked and chosen", () => {
    const { dialog } = renderPicker({ current: "backend" });

    // The path to the current place is open; other branches stay closed.
    expect(places(dialog)).toEqual(["Top of the hub", "Guides", "Backend (current place)", "Migrations", "Roadmap"]);
    expect((screen.getByRole("radio", { name: /Backend/ }) as HTMLInputElement).checked).toBe(true);
  });

  it("marks the top of the hub when the page stands there", () => {
    const { dialog } = renderPicker({ current: null });

    expect(places(dialog)).toEqual(["Top of the hub (current place)", "Guides", "Roadmap"]);
    expect((screen.getByRole("radio", { name: /Top of the hub/ }) as HTMLInputElement).checked).toBe(true);
  });

  it("sends the place chosen, a page or the top of the hub, and closes", async () => {
    const { onPick, onClose } = renderPicker({ current: "backend" });

    fireEvent.click(screen.getByRole("radio", { name: "Roadmap" }));
    choose();
    await waitFor(() => expect(onPick).toHaveBeenCalledWith("roadmap"));
    await waitFor(() => expect(onClose).toHaveBeenCalled());

    cleanup();
    const second = renderPicker({ current: "backend" });
    fireEvent.click(screen.getByRole("radio", { name: "Top of the hub" }));
    choose();
    await waitFor(() => expect(second.onPick).toHaveBeenCalledWith(null));
  });

  it("shows the pages it was told to disable, and they cannot be chosen", async () => {
    const { onPick } = renderPicker({ current: "guides", disabled: new Set(["backend", "migrations"]) });

    const backend = screen.getByRole("radio", { name: "Backend" }) as HTMLInputElement;
    expect(backend.disabled).toBe(true);
    // A click as the browser makes it: fireEvent would dispatch one to a disabled input, which no browser does.
    act(() => backend.click());
    expect(backend.checked).toBe(false);

    choose();
    await waitFor(() => expect(onPick).toHaveBeenCalledWith("guides"));
  });

  it("is operated from the keyboard: focus starts on the place chosen, the places are one group of radio buttons, and branches open from a button", () => {
    const { dialog } = renderPicker({ current: "backend" });

    expect(document.activeElement).toBe(screen.getByRole("radio", { name: /Backend/ }));
    // One group: the arrow keys move between the places, skipping the disabled ones, and Enter confirms.
    const radios = within(dialog).getAllByRole("radio") as HTMLInputElement[];
    expect(new Set(radios.map((r) => r.name)).size).toBe(1);
    expect(radios[0].closest("form")).toBe(screen.getByRole("button", { name: "Choose" }).closest("form"));

    const guidesBranch = screen.getByRole("button", { name: "Child pages of Guides" });
    expect(guidesBranch.getAttribute("aria-expanded")).toBe("true");
    fireEvent.click(guidesBranch);
    expect(places(dialog)).toEqual(["Top of the hub", "Guides", "Roadmap"]);
  });

  it("says its note, and shows a refusal of the choice and stays open", async () => {
    const onPick = vi.fn().mockRejectedValue(new ApiError("Cannot set a descendant page as parent", 400));
    const { onClose } = renderPicker({ current: null, note: <p>2 pages move.</p>, onPick });

    expect(screen.getByText("2 pages move.")).toBeTruthy();
    fireEvent.click(screen.getByRole("radio", { name: "Guides" }));
    choose();
    expect(await screen.findByText("Cannot set a descendant page as parent")).toBeTruthy();
    expect(onClose).not.toHaveBeenCalled();
    expect(screen.getByRole("dialog")).toBeTruthy();
  });
});
