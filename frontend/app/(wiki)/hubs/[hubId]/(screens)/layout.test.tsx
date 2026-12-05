import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen } from "@testing-library/react";
import type { HubRole } from "@/lib/api";
import { fakeHub, fakeMembership } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders } from "@/components/shell";
import { HUB_SCREENS } from "@/lib/screens";
import HubLayout from "../layout";
import HubScreensLayout from "./layout";

const at: { hubId?: string; segment: string | null } = { segment: null };
const replace = vi.fn();
vi.mock("next/navigation", () => ({
  useParams: () => ({ hubId: at.hubId }),
  usePathname: () => `/hubs/${at.hubId}/${at.segment}`,
  useRouter: () => ({ push: vi.fn(), replace, back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
  useSelectedLayoutSegment: () => at.segment,
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  replace.mockClear();
  load.mockClear();
});

/** A screen that says when it renders, and so when it would load what it shows. */
const load = vi.fn();
function Screen() {
  load();
  return <p>the screen</p>;
}

/** Opens the screen at `segment` of a hub in which the signed-in user has hub role `role`. */
function open(segment: string, role: HubRole) {
  const hub = fakeHub({ name: "Docs" });
  at.hubId = hub.id;
  at.segment = segment;
  const { api, user } = signedInFakeApi({ hubs: [hub] });
  api.state.members.push(fakeMembership(hub.id, user.id, role));
  renderWithApi(
    <WikiProviders>
      <HubLayout>
        <HubScreensLayout>
          <Screen />
        </HubScreensLayout>
      </HubLayout>
    </WikiProviders>,
    api
  );
  return hub.id;
}

/** Who has each screen of a hub. */
const HAVE: Record<string, HubRole[]> = {
  "needs-attention": ["admin"],
  "gap-report": ["editor", "admin"],
  "question-records": ["admin"],
  "deleted-pages": ["editor", "admin"],
  settings: ["admin"],
};

const cases = HUB_SCREENS.flatMap((s) =>
  (["viewer", "editor", "admin"] as const).map((role) => ({ segment: s.segment, role, has: HAVE[s.segment].includes(role) }))
);

describe("the gate of a hub's screens", () => {
  it("knows who has every screen of the table", () => {
    expect(Object.keys(HAVE).sort()).toEqual(HUB_SCREENS.map((s) => s.segment).sort());
  });

  it.each(cases.filter((c) => c.has))("shows $segment to a member with hub role $role", async ({ segment, role }) => {
    open(segment, role);

    expect(await screen.findByText("the screen")).toBeTruthy();
    expect(replace).not.toHaveBeenCalled();
  });

  it.each(cases.filter((c) => !c.has))(
    "sends a member with hub role $role back to the hub from $segment, and the screen never renders",
    async ({ segment, role }) => {
      const hubId = open(segment, role);

      await vi.waitFor(() => expect(replace).toHaveBeenCalledWith(`/hubs/${hubId}`));
      expect(screen.queryByText("the screen")).toBeNull();
      expect(load).not.toHaveBeenCalled();
    }
  );

  it("lets nobody into a folder that is not in the table", async () => {
    const hubId = open("not-a-screen", "admin");

    await vi.waitFor(() => expect(replace).toHaveBeenCalledWith(`/hubs/${hubId}`));
    expect(screen.queryByText("the screen")).toBeNull();
  });
});
