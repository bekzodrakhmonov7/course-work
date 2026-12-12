import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { ApiError } from "@/lib/api/errors";
import { fakeUser } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import MailSettingsPage from "./page";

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

function render() {
  const { api } = signedInFakeApi({ currentUser: systemAdministrator() });
  renderWithApi(<MailSettingsPage />, api);
  return api;
}

describe("MailSettingsPage", () => {
  it("shows the mail server in force, the password as not set, and saves a change with a password", async () => {
    const api = render();

    expect((await field("Host")).value).toBe("127.0.0.1");
    expect((await field("Port")).value).toBe("1025");
    expect((await field("TLS mode")).value).toBe("none");
    expect((await field("User name")).value).toBe("");
    expect((await field("Timeout in seconds")).value).toBe("10");
    expect((await field("Sender address")).value).toBe("Wiki <wiki@localhost>");
    expect(screen.getByText("The password is not set.")).toBeTruthy();

    fireEvent.change(await field("Host"), { target: { value: "mail.example.com" } });
    fireEvent.change(await field("Port"), { target: { value: "587" } });
    fireEvent.change(await field("TLS mode"), { target: { value: "starttls" } });
    fireEvent.change(await field("User name"), { target: { value: "wiki" } });
    fireEvent.change(await field("New password"), { target: { value: "hunter22" } });
    save();

    expect(await screen.findByText("Saved. The next mail is sent with these settings.")).toBeTruthy();
    expect(screen.getByText("The password is set.")).toBeTruthy();
    expect((await field("New password")).value).toBe("");
    expect(api.state.mailSettings).toEqual({
      host: "mail.example.com",
      port: 587,
      tls: "starttls",
      username: "wiki",
      password_set: true,
      timeout_seconds: 10,
      sender: "Wiki <wiki@localhost>",
    });
  });

  it("keeps a set password when none is typed, and clears it when asked", async () => {
    const api = render();
    api.state.mailSettings.password_set = true;

    expect(await screen.findByText("The password is set.")).toBeTruthy();
    fireEvent.change(await field("Port"), { target: { value: "2525" } });
    save();
    expect(await screen.findByText("Saved. The next mail is sent with these settings.")).toBeTruthy();
    expect(api.state.mailSettings.password_set).toBe(true);

    fireEvent.click(screen.getByLabelText("Clear the password"));
    save();

    expect(await screen.findByText("The password is not set.")).toBeTruthy();
    expect(api.state.mailSettings.password_set).toBe(false);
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

    fireEvent.click(await screen.findByRole("button", { name: "Send test mail" }));
    expect(await screen.findByText("A test mail was sent to root@example.com.")).toBeTruthy();

    api.state.testMail = { sent: false, error: "535 Authentication failed" };
    fireEvent.click(screen.getByRole("button", { name: "Send test mail" }));
    expect(
      await screen.findByText("The mail server did not take the test mail: 535 Authentication failed")
    ).toBeTruthy();
  });
});
