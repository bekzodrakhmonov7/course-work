import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor, within } from "@testing-library/react";
import type { HubRole } from "@/lib/api";
import { fakeHub, fakeMembership, fakePage, type FakeApi } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders, WikiSidebar } from "@/components/shell";
import HubLayout from "../layout";
import GapReportPage from "./page";

// A hub's editors and hub administrators read its gap report: one line per gap, with the question as last asked, how
// many times it was asked, the reason and the day, never who asked nor the time of day. It is read only.

const params: { hubId?: string } = {};
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}/gap-report`,
  useRouter: () => ({ push: vi.fn(), replace, back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  replace.mockClear();
});

/** The hub "Docs" with the page "Tea" and two gaps, as the server serves them; the signed-in user has hub role `role`. */
function hubWithGaps(role: HubRole, { archived = false } = {}) {
  const hub = fakeHub({ name: "Docs", archived_at: archived ? "2026-11-20T10:00:00Z" : null });
  params.hubId = hub.id;
  const { api, user } = signedInFakeApi({
    hubs: [hub],
    pages: [fakePage({ id: "tea", hub_id: hub.id, title: "Tea" })],
    gapReports: {
      [hub.id]: [
        { question: "What about holidays?", times_asked: 3, last_asked_on: "2026-11-19", reason: "unanswered" },
        { question: "Kas yra atostogos?", times_asked: 1, last_asked_on: "2026-11-17", reason: "unrelated" },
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
        <GapReportPage />
      </HubLayout>
    </WikiProviders>,
    api
  );
}

const sidebarLink = () => screen.queryByTitle("Gap report");

describe("the Gap report screen", () => {
  it.each<HubRole>(["editor", "admin"])(
    "shows a member with hub role %s each gap's question, count, reason and day, linked from the sidebar",
    async (role) => {
      const { api, hubId } = hubWithGaps(role);

      render(api);

      const lines = within(await screen.findByRole("list", { name: "Gap report" })).getAllByRole("listitem");
      expect(lines.map((line) => line.firstElementChild!.textContent)).toEqual([
        "What about holidays?",
        "Kas yra atostogos?",
      ]);
      expect(within(lines[0]).getByText("Asked 3 times")).toBeTruthy();
      expect(within(lines[1]).getByText("Asked 1 time")).toBeTruthy();
      expect(within(lines[0]).getByText("unanswered")).toBeTruthy();
      expect(within(lines[1]).getByText("unrelated")).toBeTruthy();
      // A date and no time of day.
      expect(lines.map((line) => line.querySelector("time")!.getAttribute("dateTime"))).toEqual([
        "2026-11-19",
        "2026-11-17",
      ]);
      expect(lines[0].querySelector("time")!.textContent).toMatch(/19/);
      expect(lines[0].querySelector("time")!.textContent).not.toMatch(/:/);
      // Read only: nothing to mark or dismiss.
      expect(lines.flatMap((line) => within(line).queryAllByRole("button"))).toEqual([]);
      expect(sidebarLink()!.getAttribute("href")).toBe(`/hubs/${hubId}/gap-report`);
      expect(sidebarLink()!.textContent).not.toMatch(/\d/);
    }
  );

  it("stays readable in an archived hub", async () => {
    const { api } = hubWithGaps("editor", { archived: true });

    render(api);

    const list = await screen.findByRole("list", { name: "Gap report" });
    expect(within(list).getAllByRole("listitem")).toHaveLength(2);
  });

  it("says so when no question ended not found", async () => {
    const { api, hubId } = hubWithGaps("editor");
    api.state.gapReports[hubId] = [];

    render(api);

    expect(await screen.findByText("No question asked here has ended “not found”.")).toBeTruthy();
  });

  it("sends a viewer back to the hub, with no link in the sidebar", async () => {
    const { api, hubId } = hubWithGaps("viewer");

    render(api);

    await waitFor(() => expect(replace).toHaveBeenCalledWith(`/hubs/${hubId}`));
    expect(sidebarLink()).toBeNull();
    expect(screen.queryByRole("list", { name: "Gap report" })).toBeNull();
    await expect(api.gapReport.read(hubId)).rejects.toMatchObject({ status: 403 });
  });
});
