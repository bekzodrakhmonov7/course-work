import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { ApiError } from "@/lib/api/errors";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { AssistantSection } from "./assistant-section";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const field = async (label: string) => (await screen.findByLabelText(label)) as HTMLInputElement;
const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });

describe("AssistantSection", () => {
  it("says the wait between tokens leaves the whole answer without a time limit", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<AssistantSection />, api);

    await field("Wait between tokens");

    expect(screen.getByText("Past it the question ends failed; the whole answer has no time limit.")).toBeTruthy();
  });

  it("shows what the assistant is given and waits for, and saves a change", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<AssistantSection />, api);

    expect((await field("Exchanges sent with a question")).value).toBe("3");
    expect((await field("Sentences given")).value).toBe("10");
    expect((await field("Neighbours to each side")).value).toBe("2");
    expect((await field("Prompt token budget")).value).toBe("16500");
    expect((await field("Longest question")).value).toBe("2000");
    expect((await field("Wait for the first token")).value).toBe("120");
    expect((await field("Wait between tokens")).value).toBe("60");
    expect(screen.getByRole("status").textContent).toBe(
      "In effect: With a question of up to 2000 characters the answering model is given 10 sentences, each with 2 " +
        "neighbours to each side, and the last 3 exchanges, within 16500 tokens. Its first token is waited for 120 " +
        "seconds, each one after 60 seconds."
    );

    fireEvent.change(await field("Exchanges sent with a question"), { target: { value: "0" } });
    fireEvent.change(await field("Longest question"), { target: { value: "500" } });
    save();

    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe(
      "Saved. With a question of up to 500 characters the answering model is given 10 sentences, each with 2 " +
        "neighbours to each side, and no earlier exchange, within 16500 tokens. Its first token is waited for 120 " +
        "seconds, each one after 60 seconds."
    );
    expect(api.state.assistant).toEqual({
      chat_exchanges_sent: 0,
      sentences_given: 10,
      neighbours_each_side: 2,
      prompt_max_tokens: 16500,
      question_max_chars: 500,
      answer_first_token_wait_seconds: 120,
      answer_between_tokens_wait_seconds: 60,
    });
  });

  it(
    "shows the neighbours to each side beside the sentences given, with their unit and bounds, and saves a change",
    async () => {
      const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
      renderWithApi(<AssistantSection />, api);

      const neighbours = await field("Neighbours to each side");
      const labels = screen.getAllByRole("textbox").map((box) => (box as HTMLInputElement).labels![0].textContent);
      expect(labels.indexOf("Neighbours to each side")).toBe(labels.indexOf("Sentences given") + 1);
      const about = neighbours
        .getAttribute("aria-describedby")!
        .split(" ")
        .map((id) => document.getElementById(id)!.textContent);
      expect(about.slice(0, 2)).toEqual(["sentences", "0 to 3"]);
      expect(neighbours.value).toBe("2");

      fireEvent.change(neighbours, { target: { value: "1" } });
      save();

      expect(await screen.findByText("Saved.")).toBeTruthy();
      expect(screen.getByRole("status").textContent).toBe(
        "Saved. With a question of up to 2000 characters the answering model is given 10 sentences, each with 1 " +
          "neighbour to each side, and the last 3 exchanges, within 16500 tokens. Its first token is waited for 120 " +
          "seconds, each one after 60 seconds."
      );
      expect(api.state.assistant.neighbours_each_side).toBe(1);
      expect(api.state.assistant.sentences_given).toBe(10);
    },
  );

  it("shows the server's sentence when it refuses the neighbours to each side out of their bounds", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    const sentence = "The neighbours to each side must be a whole number from 0 to 3.";
    api.refuse("assistant.set", new ApiError(sentence, 422));
    renderWithApi(<AssistantSection />, api);

    fireEvent.change(await field("Neighbours to each side"), { target: { value: "4" } });
    save();

    expect(await screen.findByText(sentence)).toBeTruthy();
    expect(screen.queryByText("Saved.")).toBeNull();
    expect(api.state.assistant.neighbours_each_side).toBe(2);
  });

  it("shows the server's sentence when it refuses a value, and changes nothing", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    const sentence = "The sentences given must be a whole number from 1 to 50.";
    api.refuse("assistant.set", new ApiError(sentence, 422));
    renderWithApi(<AssistantSection />, api);

    fireEvent.change(await field("Sentences given"), { target: { value: "51" } });
    save();

    expect(await screen.findByText(sentence)).toBeTruthy();
    expect(screen.queryByText("Saved.")).toBeNull();
    expect(api.state.assistant.sentences_given).toBe(10);
  });
});
