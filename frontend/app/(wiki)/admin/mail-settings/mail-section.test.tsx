import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { ApiError } from "@/lib/api/errors";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { MailSection } from "./mail-section";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
});

const field = async (label: string) => (await screen.findByLabelText(label)) as HTMLInputElement;
const tlsMode = async (name: string) =>
  within(await screen.findByRole("radiogroup", { name: "TLS mode" })).getByRole<HTMLInputElement>("radio", { name });
const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
const save = () => press("Save");
const systemAdministrator = () => fakeUser({ email: "root@example.com", role: "admin" });
/** The card's footer: the paragraph that begins with one of its leads. */
const footer = (lead: string) => screen.getByText(lead).closest("p")!.textContent;

/** The change the first test types, as sent without the password, and as the server keeps it. */
const SENT = {
  host: "mail.example.com",
  port: 587,
  tls: "starttls" as const,
  username: "wiki",
  timeout_seconds: 10,
  sender: "Wiki <wiki@localhost>",
};
const SAVED = { ...SENT, password_set: false };

function render() {
  const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
  renderWithApi(<MailSection />, api);
  return api;
}

describe("MailSection", () => {
  it("shows the mail server in force, the password as not set, and saves a change with a password", async () => {
    const api = render();

    expect((await field("Host")).value).toBe("127.0.0.1");
    expect((await field("Port")).value).toBe("1025");
    expect((await tlsMode("None")).checked).toBe(true);
    expect(screen.getByText(/^In the clear, not encrypted\./)).toBeTruthy();
    expect((await field("User name")).value).toBe("");
    expect((await field("Timeout")).value).toBe("10");
    expect((await field("Sender address")).value).toBe("Wiki <wiki@localhost>");
    expect(screen.getByText("Not set")).toBeTruthy();
    expect(footer("In effect:")).toBe(
      "In effect: Mail goes through 127.0.0.1:1025 in the clear, without signing in, from Wiki <wiki@localhost>."
    );

    fireEvent.change(await field("Host"), { target: { value: "mail.example.com" } });
    fireEvent.change(await field("Port"), { target: { value: "587" } });
    fireEvent.click(await tlsMode("STARTTLS"));
    expect(screen.getByText("Upgraded after connecting, usually port 587.")).toBeTruthy();
    fireEvent.change(await field("User name"), { target: { value: "wiki" } });
    press("Set a password");
    fireEvent.change(await field("New password"), { target: { value: "hunter22" } });
    expect(footer("After saving:")).toBe(
      "After saving: Mail goes through mail.example.com:587 over STARTTLS, signed in as wiki, from Wiki <wiki@localhost>."
    );
    // The server answers that a password is set now.
    const set = vi.spyOn(api.mailSettings, "set");
    set.mockResolvedValueOnce({ ...SAVED, password_set: true });
    save();

    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(screen.getByText("Set")).toBeTruthy();
    expect(screen.queryByLabelText("New password")).toBeNull();
    expect(set).toHaveBeenCalledWith({ ...SENT, password: "hunter22" });
  });

  it("sends no password when none is typed, and none to clear it when asked", async () => {
    const api = render();
    api.state.mailSettings.password_set = true;
    const set = vi.spyOn(api.mailSettings, "set");

    expect(await screen.findByText("Set")).toBeTruthy();
    fireEvent.change(await field("Port"), { target: { value: "2525" } });
    save();
    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(set).toHaveBeenLastCalledWith(expect.not.objectContaining({ password: expect.anything() }));
    expect(screen.getByText("Set")).toBeTruthy();

    // The server answers that the password is cleared.
    set.mockResolvedValueOnce({ ...api.state.mailSettings, password_set: false });
    press("Clear");
    expect(screen.getByText("Cleared when you save")).toBeTruthy();
    save();

    expect(await screen.findByText("Not set")).toBeTruthy();
    expect(set).toHaveBeenLastCalledWith(expect.objectContaining({ password: null }));
  });

  it("opens the box of a new password on Replace, and keeps the password as it is on Cancel or with nothing typed", async () => {
    const api = render();
    api.state.mailSettings.password_set = true;
    const set = vi.spyOn(api.mailSettings, "set");

    expect(await screen.findByText("Set")).toBeTruthy();
    expect(screen.queryByLabelText("New password")).toBeNull();
    press("Replace");
    // Nothing typed is no change yet.
    expect(await field("New password")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();

    fireEvent.change(await field("New password"), { target: { value: "hunter22" } });
    expect(screen.getByRole("button", { name: "Save" })).toBeTruthy();
    press("Cancel");

    expect(screen.getByText("Set")).toBeTruthy();
    expect(screen.queryByLabelText("New password")).toBeNull();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();

    // Opened and left empty beside another change, it is not sent.
    press("Replace");
    fireEvent.change(await field("Port"), { target: { value: "2525" } });
    save();
    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(set).toHaveBeenCalledTimes(1);
    expect(set).toHaveBeenLastCalledWith(expect.not.objectContaining({ password: expect.anything() }));
  });

  it("takes back the clearing of the password with Keep it, and everything typed with Discard", async () => {
    const api = render();
    api.state.mailSettings.password_set = true;
    const set = vi.spyOn(api.mailSettings, "set");

    expect(await screen.findByText("Set")).toBeTruthy();
    press("Clear");
    expect(screen.getByRole("button", { name: "Save" })).toBeTruthy();
    press("Keep it");
    expect(screen.getByText("Set")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();

    press("Clear");
    fireEvent.change(await field("Host"), { target: { value: "mail.example.com" } });
    press("Discard");

    expect((await field("Host")).value).toBe("127.0.0.1");
    expect(screen.getByText("Set")).toBeTruthy();
    expect(screen.queryByText("Cleared when you save")).toBeNull();
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
    expect(set).not.toHaveBeenCalled();
  });

  it("shows the server's sentence when it refuses a value, and changes nothing", async () => {
    const api = render();
    const sentence = "The mail server's port must be a whole number from 1 to 65535.";
    api.refuse("mailSettings.set", new ApiError(sentence, 422));

    fireEvent.change(await field("Port"), { target: { value: "70000" } });
    save();

    expect(await screen.findByText(sentence)).toBeTruthy();
    expect(api.state.mailSettings.port).toBe(1025);
  });

  it("sends a test mail and says whether the mail server took it or the error it gave", async () => {
    const api = render();

    expect(await screen.findByText("Goes to your own address, with the settings saved.")).toBeTruthy();
    press("Send test mail");
    expect(await screen.findByText("A test mail was sent to root@example.com.")).toBeTruthy();

    api.state.testMail = { sent: false, error: "535 Authentication failed" };
    press("Send test mail");
    expect(
      await screen.findByText("The mail server did not take the test mail: 535 Authentication failed")
    ).toBeTruthy();
  });

  it("sends no test mail while the card holds a change, and says to save first", async () => {
    const api = render();
    const sendTestMail = vi.spyOn(api.mailSettings, "sendTestMail");

    const test = await screen.findByRole<HTMLButtonElement>("button", { name: "Send test mail" });
    press("Send test mail");
    expect(await screen.findByText("A test mail was sent to root@example.com.")).toBeTruthy();

    fireEvent.change(await field("Port"), { target: { value: "2525" } });

    expect(test.disabled).toBe(true);
    expect(screen.getByText("Save first: a test mail uses the settings saved.")).toBeTruthy();
    // What the earlier test said was of the settings before.
    expect(screen.queryByText("A test mail was sent to root@example.com.")).toBeNull();
    fireEvent.click(test);
    expect(sendTestMail).toHaveBeenCalledTimes(1);

    save();
    expect(await screen.findByText("Saved.")).toBeTruthy();
    expect(test.disabled).toBe(false);
    expect(screen.getByText("Goes to your own address, with the settings saved.")).toBeTruthy();
  });
});
