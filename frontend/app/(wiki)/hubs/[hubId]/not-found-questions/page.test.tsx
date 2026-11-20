import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import type { HubRole } from "@/lib/api";
import { fakeHub, fakeMembership, fakePage, type FakeApi } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders, WikiSidebar } from "@/components/shell";
import HubLayout from "../layout";
import NotFoundQuestionsPage from "./page";

// A hub administrator reads the questions of the hub that ended "not found": the text, the reason and the time, newest
// first, and not who asked. It is read only, with no number in the sidebar.

const params: { hubId?: string } = {};
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}/not-found-questions`,
  useRouter: () => ({ push: vi.fn(), replace, back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  replace.mockClear();
});

/** The hub "Docs" with the page "Tea", where three questions ended "not found"; the signed-in user has hub role `role`. */
function hubWithNotFoundQuestions(role: HubRole, { archived = false } = {}) {
  const hub = fakeHub({ name: "Docs", archived_at: archived ? "2026-11-20T10:00:00Z" : null });
  params.hubId = hub.id;
  const { api, user } = signedInFakeApi({
    hubs: [hub],
    pages: [fakePage({ id: "tea", hub_id: hub.id, title: "Tea" })],
    notFoundQuestions: {
      [hub.id]: [
        { question: "Kas yra atostogos?", reason: "unrelated", asked_at: "2026-11-17T09:30:00Z" },
        { question: "What about holidays?", reason: "unanswered", asked_at: "2026-11-17T09:33:00Z" },
        { question: "What about holidays?", reason: "unanswered", asked_at: "2026-11-17T09:32:00Z" },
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
        <NotFoundQuestionsPage />
      </HubLayout>
    </WikiProviders>,
    api
  );
}

const sidebarLink = () => screen.queryByTitle("Not found questions");

describe("the Not found questions screen", () => {
  it("lists each question with its reason and time, newest first, the same question twice as two lines", async () => {
    const { api, hubId } = hubWithNotFoundQuestions("admin");

    render(api);

    const lines = within(await screen.findByRole("list", { name: "Not found questions" })).getAllByRole("listitem");
    expect(lines.map((line) => line.firstElementChild!.textContent)).toEqual([
      "What about holidays?",
      "What about holidays?",
      "Kas yra atostogos?",
    ]);
    expect(lines.map((line) => line.querySelector("time")!.getAttribute("dateTime"))).toEqual([
      "2026-11-17T09:33:00Z",
      "2026-11-17T09:32:00Z",
      "2026-11-17T09:30:00Z",
    ]);
    expect(within(lines[0]).getByText("unanswered")).toBeTruthy();
    expect(within(lines[2]).getByText("unrelated")).toBeTruthy();
    // Read only: nothing to mark, group or dismiss.
    expect(lines.flatMap((line) => within(line).queryAllByRole("button"))).toEqual([]);
    // The sidebar links the screen, without a number.
    expect(sidebarLink()!.getAttribute("href")).toBe(`/hubs/${hubId}/not-found-questions`);
    expect(sidebarLink()!.textContent).not.toMatch(/\d/);
  });

  it("stays readable in an archived hub", async () => {
    const { api } = hubWithNotFoundQuestions("admin", { archived: true });

    render(api);

    const list = await screen.findByRole("list", { name: "Not found questions" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(3);
  });

  it("says so when no question ended not found", async () => {
    const { api, hubId } = hubWithNotFoundQuestions("admin");
    api.state.notFoundQuestions[hubId] = [];

    render(api);

    expect(await screen.findByText("No question asked here has ended “not found”.")).toBeTruthy();
  });

  it.each<HubRole>(["editor", "viewer"])("sends a member with hub role %s back to the hub", async (role) => {
    const { api, hubId } = hubWithNotFoundQuestions(role);

    render(api);

    await waitFor(() => expect(replace).toHaveBeenCalledWith(`/hubs/${hubId}`));
    expect(sidebarLink()).toBeNull();
    await expect(api.notFoundQuestions.list(hubId)).rejects.toMatchObject({ status: 403 });
  });
});
