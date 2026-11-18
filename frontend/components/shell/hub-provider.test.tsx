import { afterEach, describe, expect, it } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api";
import { fakeHub, fakeMembership, fakePage } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { HubProvider, useHub } from "./hub-provider";

function Probe() {
  const hub = useHub();
  return (
    <div>
      <span data-testid="status">{hub.status}</span>
      {hub.status === "ready" && (
        <>
          <span data-testid="hub">{hub.hub.name}</span>
          <span data-testid="pages">{hub.pages.map((p) => p.title).join(",")}</span>
          <span data-testid="role">{hub.myRole.role}</span>
          <button onClick={() => void hub.refreshPages()}>refresh</button>
        </>
      )}
      {hub.status === "error" && (
        <>
          <span data-testid="kind">{hub.error.kind}</span>
          <button onClick={hub.retry}>retry</button>
        </>
      )}
    </div>
  );
}

afterEach(() => {
  cleanup();
  localStorage.clear();
});

describe("HubProvider", () => {
  it("is idle when no hub is in the URL", async () => {
    const { api } = signedInFakeApi();
    renderWithApi(
      <HubProvider hubId={null}>
        <Probe />
      </HubProvider>,
      api
    );
    expect(screen.getByTestId("status").textContent).toBe("idle");
  });

  it("loads the hub, its pages and my role, then reports ready", async () => {
    const hub = fakeHub({ name: "Docs" });
    const { api, user } = signedInFakeApi({
      hubs: [hub],
      pages: [fakePage({ hub_id: hub.id, title: "Intro" })],
    });
    api.state.members.push({ hub_id: hub.id, user_id: user.id, role: "editor", created_at: "", updated_at: "" });

    renderWithApi(
      <HubProvider hubId={hub.id}>
        <Probe />
      </HubProvider>,
      api
    );

    expect((await screen.findByTestId("hub")).textContent).toBe("Docs");
    expect(screen.getByTestId("pages").textContent).toBe("Intro");
    expect(screen.getByTestId("role").textContent).toBe("editor");
  });

  it("reports not_found for a hub that does not exist", async () => {
    const { api } = signedInFakeApi();
    renderWithApi(
      <HubProvider hubId="missing">
        <Probe />
      </HubProvider>,
      api
    );
    expect((await screen.findByTestId("kind")).textContent).toBe("not_found");
  });

  it("recovers from a network failure when retry is called", async () => {
    const hub = fakeHub({ name: "Docs" });
    const { api, user } = signedInFakeApi({ hubs: [hub] });
    api.state.members.push(fakeMembership(hub.id, user.id));
    const realGet = api.hubs.get;
    let offline = true;
    api.hubs.get = async (id) => {
      if (offline) throw ApiError.network();
      return realGet(id);
    };

    renderWithApi(
      <HubProvider hubId={hub.id}>
        <Probe />
      </HubProvider>,
      api
    );
    expect((await screen.findByTestId("kind")).textContent).toBe("network");

    offline = false;
    fireEvent.click(screen.getByText("retry"));
    expect((await screen.findByTestId("hub")).textContent).toBe("Docs");
  });

  it("drops a late response for a hub that is no longer active", async () => {
    const a = fakeHub({ name: "A" });
    const b = fakeHub({ name: "B" });
    const { api, user } = signedInFakeApi({ hubs: [a, b] });
    api.state.members.push(fakeMembership(a.id, user.id), fakeMembership(b.id, user.id));
    const realGet = api.hubs.get;
    let releaseA!: () => void;
    const gateA = new Promise<void>((resolve) => {
      releaseA = resolve;
    });
    api.hubs.get = async (id) => {
      if (id === a.id) await gateA;
      return realGet(id);
    };

    const { rerenderWithApi } = renderWithApi(
      <HubProvider hubId={a.id}>
        <Probe />
      </HubProvider>,
      api
    );
    await waitFor(() => expect(screen.getByTestId("status").textContent).toBe("loading"));

    rerenderWithApi(
      <HubProvider hubId={b.id}>
        <Probe />
      </HubProvider>
    );
    expect((await screen.findByTestId("hub")).textContent).toBe("B");

    await act(async () => {
      releaseA();
      await Promise.resolve();
    });
    expect(screen.getByTestId("hub").textContent).toBe("B");
  });

  it("refreshPages picks up a page created elsewhere without leaving ready", async () => {
    const hub = fakeHub();
    const { api, user } = signedInFakeApi({ hubs: [hub], pages: [fakePage({ hub_id: hub.id, title: "First" })] });
    api.state.members.push(fakeMembership(hub.id, user.id, "editor"));

    renderWithApi(
      <HubProvider hubId={hub.id}>
        <Probe />
      </HubProvider>,
      api
    );
    expect((await screen.findByTestId("pages")).textContent).toBe("First");

    await api.pages.create(hub.id, { title: "Second", content: "" });
    fireEvent.click(screen.getByText("refresh"));
    await waitFor(() => expect(screen.getByTestId("pages").textContent).toBe("First,Second"));
    expect(screen.getByTestId("status").textContent).toBe("ready");
  });
});
