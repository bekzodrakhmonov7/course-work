import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { ApiError } from "@/lib/api/errors";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { AttachmentLimitsSection } from "./attachment-limits-section";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const LARGEST = "Largest attachment";
const UNPACKED = "Largest an Office file may unpack to";
const input = async (label: string) => (await screen.findByLabelText(label)) as HTMLInputElement;
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });

describe("AttachmentLimitsSection", () => {
  it("shows the limits in force and saves others", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<AttachmentLimitsSection />, api);

    const largest = await input(LARGEST);
    const unpacked = await input(UNPACKED);
    expect([largest.value, unpacked.value]).toEqual(["25", "100"]);
    fireEvent.change(largest, { target: { value: "10" } });
    fireEvent.change(unpacked, { target: { value: "50" } });
    save();

    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe(
      "Saved. A file uploaded from now on may have 10 MB, and an Office file may unpack to 50 MB."
    );
    expect(api.state.attachmentLimits).toEqual({ largest_attachment_mb: 10, largest_unpacked_attachment_mb: 50 });
  });

  it("shows the server's sentence when it refuses a limit, and changes nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    const sentence = "The MB an attachment may have must be a whole number from 1 to 1024.";
    api.refuse("attachmentLimits.set", new ApiError(sentence, 422));
    renderWithApi(<AttachmentLimitsSection />, api);

    fireEvent.change(await input(LARGEST), { target: { value: "2000" } });
    save();

    expect(await screen.findByText(sentence)).toBeTruthy();
    expect(screen.queryByText("Saved.")).toBeNull();
    expect(api.state.attachmentLimits).toEqual({ largest_attachment_mb: 25, largest_unpacked_attachment_mb: 100 });
  });
});
