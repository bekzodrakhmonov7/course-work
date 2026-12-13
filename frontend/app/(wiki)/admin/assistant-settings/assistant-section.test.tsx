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
  it("shows what the assistant is given and waits for, and saves a change", async () => {
    const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
    renderWithApi(<AssistantSection />, api);

    expect((await field("Exchanges sent with a question")).value).toBe("3");
    expect((await field("Sentences given")).value).toBe("10");
    expect((await field("Prompt token budget")).value).toBe("16500");
    expect((await field("Longest question")).value).toBe("2000");
    expect((await field("Wait for the first token")).value).toBe("120");
    expect((await field("Wait between tokens")).value).toBe("60");
    expect(screen.getByRole("status").textContent).toBe(
      "In effect: With a question of up to 2000 characters the answering model is given 10 sentences and the last " +
        "3 exchanges, within 16500 tokens. Its first token is waited for 120 seconds, each one after 60 seconds."
    );

    fireEvent.change(await field("Exchanges sent with a question"), { target: { value: "0" } });
    fireEvent.change(await field("Longest question"), { target: { value: "500" } });
    save();

    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(screen.getByRole("status").textContent).toBe(
      "Saved. With a question of up to 500 characters the answering model is given 10 sentences and no earlier " +
        "exchange, within 16500 tokens. Its first token is waited for 120 seconds, each one after 60 seconds."
    );
    expect(api.state.assistant).toEqual({
      chat_exchanges_sent: 0,
      sentences_given: 10,
      prompt_max_tokens: 16500,
      question_max_chars: 500,
      answer_first_token_wait_seconds: 120,
      answer_between_tokens_wait_seconds: 60,
    });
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
