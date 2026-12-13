import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { ApiError } from "@/lib/api/errors";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { IndexingSection } from "./indexing-section";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const LABELS = [
  "A delayed version is noticed after",
  "Versions a hub may have waiting",
  "Passage size",
  "Passage overlap",
];
const input = async (label: string) => (await screen.findByLabelText(label)) as HTMLInputElement;
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });
const DEFAULTS = {
  delay_notice_minutes: 15,
  most_waiting_versions: 100,
  passage_size_tokens: 500,
  passage_overlap_tokens: 50,
};

describe("IndexingSection", () => {
  it("shows the settings in force and saves others", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<IndexingSection />, api);

    const inputs = await Promise.all(LABELS.map(input));
    expect(inputs.map((i) => i.value)).toEqual(["15", "100", "500", "50"]);
    ["30", "20", "300", "0"].forEach((value, n) => fireEvent.change(inputs[n], { target: { value } }));
    save();

    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe(
      "Saved. A version delayed for 30 minutes is noticed, and a hub may have 20 versions waiting. A version indexed " +
        "from now on is cut into passages of 300 tokens, overlapping by 0."
    );
    expect(api.state.indexingSettings).toEqual({
      delay_notice_minutes: 30,
      most_waiting_versions: 20,
      passage_size_tokens: 300,
      passage_overlap_tokens: 0,
    });
  });

  it("shows the server's sentence when it refuses a value, and changes nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    const sentence = "The overlap must be smaller than the passage size.";
    api.refuse("indexingSettings.set", new ApiError(sentence, 422));
    renderWithApi(<IndexingSection />, api);

    fireEvent.change(await input("Passage overlap"), { target: { value: "500" } });
    save();

    expect(await screen.findByText(sentence)).toBeTruthy();
    expect(screen.queryByText("Saved.")).toBeNull();
    expect(api.state.indexingSettings).toEqual(DEFAULTS);
  });
});
