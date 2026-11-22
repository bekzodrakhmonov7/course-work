import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { HubRole } from "@/lib/api";
import { fakeHub, fakeMembership, fakeQuestionRecord, type FakeApi } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders, WikiSidebar } from "@/components/shell";
import HubLayout from "../layout";
import QuestionRecordsPage from "./page";

// A hub's administrators read its question records, newest first, filtered by end and period: the day, the question,
// the answer, the end, the model, the times, the tokens and the passages; never who asked nor the time of day.

const params: { hubId?: string } = {};
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}/question-records`,
  useRouter: () => ({ push: vi.fn(), replace, back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  replace.mockClear();
});

/** The hub "Docs" with two records, newest first, as the server serves them; the signed-in user has hub role `role`. */
function hubWithRecords(role: HubRole) {
  const hub = fakeHub({ name: "Docs" });
  params.hubId = hub.id;
  const { api, user } = signedInFakeApi({
    hubs: [hub],
    questionRecords: {
      [hub.id]: [
        fakeQuestionRecord({
          asked_on: "2026-11-19",
          question: "How do I book leave?",
          answer: "Ask your lead [1]. See [7].",
          end: "unsupported",
          model: "local-answering",
          provider: "local",
          location: "on_premises",
          tokens_in: 812,
          tokens_out: 37,
          found: [
            {
              passage_id: "p1",
              position: 4,
              page_id: "leave",
              attachment_id: null,
              title: "Leave",
              version_id: "v1",
              version_number: 3,
              distance: 0.21,
              meaning_place: 1,
              word_place: 2,
            },
          ],
          named: [1],
          invented: [7],
        }),
        fakeQuestionRecord({
          asked_on: "2026-11-17",
          question: "Kas yra atostogos?",
          answer: 'I couldn\'t find an answer to this in the "Docs" hub.',
          end: "not_found",
          reason: "unrelated",
        }),
      ],
    },
  });
  api.state.members.push(fakeMembership(hub.id, user.id, role));
  return { api, hubId: hub.id };
}

function render(api: FakeApi) {
  renderWithApi(
    <WikiProviders>
      <WikiSidebar />
      <HubLayout>
        <QuestionRecordsPage />
      </HubLayout>
    </WikiProviders>,
    api
  );
}

const sidebarLink = () => screen.queryByTitle("Question records");

describe("the Question records screen", () => {
  it("shows a hub administrator each record's day, question, end and model, linked from the sidebar", async () => {
    const { api, hubId } = hubWithRecords("admin");

    render(api);

    const table = await screen.findByRole("table", { name: "Question records" });
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows.map((row) => within(row).getByRole("button").textContent)).toEqual([
      "How do I book leave?",
      "Kas yra atostogos?",
    ]);
    expect(within(rows[0]).getByText("Unsupported")).toBeTruthy();
    expect(within(rows[1]).getByText("Not found: unrelated")).toBeTruthy();
    expect(within(rows[0]).getByText("local-answering")).toBeTruthy();
    // A date and no time of day.
    const day = rows[0].querySelector("time")!;
    expect(day.getAttribute("dateTime")).toBe("2026-11-19");
    expect(day.textContent).not.toMatch(/:/);
    expect(screen.getByText("Page 1 of 1, 2 records")).toBeTruthy();
    expect(sidebarLink()!.getAttribute("href")).toBe(`/hubs/${hubId}/question-records`);
  });

  it("opens a record to show its answer, provider, times, tokens and passages", async () => {
    const { api } = hubWithRecords("admin");

    render(api);

    fireEvent.click(await screen.findByRole("button", { name: "How do I book leave?" }));

    const details = screen.getByRole("region", { name: "Record of How do I book leave?" });
    expect(within(details).getByText("Ask your lead [1]. See [7].")).toBeTruthy();
    expect(within(details).getByText(/local, on-premises/)).toBeTruthy();
    expect(within(details).getByText(/812 in, 37 out/)).toBeTruthy();
    expect(within(details).getByText(/\[1\] Leave, version 3; passage p1, position 4/)).toBeTruthy();
    expect(within(details).getByText(/named/)).toBeTruthy();
    expect(within(details).getByText("Invented passage numbers: 7")).toBeTruthy();
  });

  it("filters the records by end", async () => {
    const { api } = hubWithRecords("admin");

    render(api);
    await screen.findByRole("table", { name: "Question records" });
    fireEvent.change(screen.getByLabelText("End"), { target: { value: "not_found" } });

    await waitFor(() => expect(screen.queryByRole("button", { name: "How do I book leave?" })).toBeNull());
    expect(screen.getByRole("button", { name: "Kas yra atostogos?" })).toBeTruthy();
  });

  it.each(["CSV", "JSON"] as const)("downloads every record as %s, one question_records_exported event", async (format) => {
    const { api, hubId } = hubWithRecords("admin");
    const saved: { blob: Blob; name: string }[] = [];
    // jsdom makes no object URLs and saves nothing; a download is a click on a link with a file name.
    Object.assign(URL, {
      createObjectURL: (blob: Blob) => (saved.push({ blob, name: "" }), "blob:test/records"),
      revokeObjectURL: vi.fn(),
    });
    const click = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(function (this: HTMLAnchorElement) {
        saved[saved.length - 1].name = this.download;
      });

    render(api);
    fireEvent.click(await screen.findByRole("button", { name: `Export ${format}` }));

    await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
    const extension = format.toLowerCase();
    expect(saved[0].name).toBe(`question-records-${hubId}.${extension}`);
    // jsdom's Blob has no `text()`.
    const text = await new Promise<string>((resolve) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result as string);
      reader.readAsText(saved[0].blob);
    });
    expect(text).toContain("How do I book leave?");
    expect(text).toContain("Kas yra atostogos?");
    expect(text.indexOf("How do I book leave?")).toBeLessThan(text.indexOf("Kas yra atostogos?"));
    const exported = api.state.securityEvents.filter((e) => e.type === "question_records_exported");
    expect(exported.map((e) => [e.hub?.id, e.details])).toEqual([[hubId, { format: extension }]]);
    click.mockRestore();
  });

  it.each<HubRole>(["editor", "viewer"])("sends a member with hub role %s back to the hub, with no link", async (role) => {
    const { api, hubId } = hubWithRecords(role);

    render(api);

    await waitFor(() => expect(replace).toHaveBeenCalledWith(`/hubs/${hubId}`));
    expect(sidebarLink()).toBeNull();
    expect(screen.queryByRole("table", { name: "Question records" })).toBeNull();
    await expect(api.questionRecords.list(hubId)).rejects.toMatchObject({ status: 403 });
    await expect(api.questionRecords.export(hubId, "json")).rejects.toMatchObject({ status: 403 });
  });
});
