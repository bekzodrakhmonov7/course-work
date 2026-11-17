import { afterEach, describe, expect, it, vi } from "vitest";
import type { ReactNode } from "react";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { HubProvider, useActivePage } from "@/components/shell";
import { fakeHub, fakeMembership, fakePage } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import HubLayout from "../../layout";
import PageLayout from "./layout";

const params = vi.hoisted(() => ({ current: { hubId: "", pageId: "" } }));

vi.mock("next/navigation", () => ({
  useParams: () => params.current,
  useRouter: () => ({ push: vi.fn(), replace: vi.fn(), back: vi.fn() }),
  usePathname: () => "/",
  useSearchParams: () => new URLSearchParams(),
}));

/** A route below the gate: it may call useActivePage() without checks. */
function Child() {
  const { page } = useActivePage();
  return <h1>{page.title}</h1>;
}

/** Another route below the same gate: it hands back the page a save returned. */
function SavingChild() {
  const { page, replace } = useActivePage();
  return <button onClick={() => replace({ ...page, title: "Renamed" })}>save</button>;
}

/** The real nesting: hub gate → page gate → route. */
function tree(hubId: string, route: ReactNode) {
  return (
    <HubProvider hubId={hubId}>
      <HubLayout>
        <PageLayout>{route}</PageLayout>
      </HubLayout>
    </HubProvider>
  );
}

function mount(hubId: string, pageId: string, api: ReturnType<typeof signedInFakeApi>["api"]) {
  params.current = { hubId, pageId };
  return renderWithApi(tree(hubId, <Child />), api);
}

afterEach(() => {
  cleanup();
  localStorage.clear();
});

describe("page gate layout", () => {
  it("shows the skeleton, then renders the route once the page is loaded", async () => {
    const hub = fakeHub();
    const page = fakePage({ hub_id: hub.id, title: "Intro" });
    const { api, user } = signedInFakeApi({ hubs: [hub], pages: [page] });
    api.state.members.push(fakeMembership(hub.id, user.id));

    const { container } = mount(hub.id, page.id, api);

    expect(screen.queryByText("Intro")).toBeNull();
    expect(container.querySelector(".animate-spin")).not.toBeNull();
    expect((await screen.findByRole("heading")).textContent).toBe("Intro");
  });

  it("shows the error and a way back to the hub when the page does not exist", async () => {
    const hub = fakeHub();
    const { api, user } = signedInFakeApi({ hubs: [hub] });
    api.state.members.push(fakeMembership(hub.id, user.id));

    mount(hub.id, "missing", api);

    await screen.findByText("Page not found");
    const back = screen.getByText("Back to hub");
    expect(back.getAttribute("href")).toBe(`/hubs/${hub.id}`);
    expect(screen.queryByRole("heading")).toBeNull();
  });

  it("keeps one load while the route below it changes, and the next route sees a replaced page", async () => {
    const hub = fakeHub();
    const page = fakePage({ hub_id: hub.id, title: "Intro" });
    const { api, user } = signedInFakeApi({ hubs: [hub], pages: [page] });
    api.state.members.push(fakeMembership(hub.id, user.id));
    const realGet = api.pages.get;
    let gets = 0;
    api.pages.get = async (hubId, pageId) => {
      gets++;
      return realGet(hubId, pageId);
    };

    const { rerenderWithApi } = mount(hub.id, page.id, api);
    expect((await screen.findByRole("heading")).textContent).toBe("Intro");

    // Reader → editor: the layout stays mounted, only the route changes.
    rerenderWithApi(tree(hub.id, <SavingChild />));
    fireEvent.click(screen.getByText("save"));

    // Editor → reader.
    rerenderWithApi(tree(hub.id, <Child />));
    expect(screen.getByRole("heading").textContent).toBe("Renamed");
    expect(gets).toBe(1);
  });
});
