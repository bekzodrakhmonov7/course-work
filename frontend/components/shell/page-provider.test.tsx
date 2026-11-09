import { afterEach, describe, expect, it } from "vitest";
import { act, cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import type { PagePublic } from "@/lib/api";
import { fakeHub, fakePage } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { PageProvider, useActivePage, usePage } from "./page-provider";

/** Reads the page in whatever state it is in; `replace` swaps in a renamed copy. */
function Probe() {
  const res = usePage();
  return (
    <div>
      <span data-testid="status">{res.status}</span>
      {res.status === "ready" && <Ready />}
      {res.status === "error" && <span data-testid="kind">{res.error.kind}</span>}
    </div>
  );
}

function Ready() {
  const { page, replace } = useActivePage();
  return (
    <>
      <span data-testid="title">{page.title}</span>
      <button onClick={() => replace({ ...page, title: "Renamed" })}>rename</button>
    </>
  );
}

/** A promise whose settlement the test controls. */
function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

afterEach(() => {
  cleanup();
  localStorage.clear();
});

describe("PageProvider", () => {
  it("loads the page and exposes it once ready", async () => {
    const hub = fakeHub();
    const page = fakePage({ hub_id: hub.id, title: "Intro" });
    const { api } = signedInFakeApi({ hubs: [hub], pages: [page] });

    renderWithApi(
      <PageProvider hubId={hub.id} pageId={page.id}>
        <Probe />
      </PageProvider>,
      api
    );

    expect(screen.getByTestId("status").textContent).toBe("loading");
    expect((await screen.findByTestId("title")).textContent).toBe("Intro");
    expect(screen.getByTestId("status").textContent).toBe("ready");
  });

  it("reports not_found for a page that does not exist", async () => {
    const hub = fakeHub();
    const { api } = signedInFakeApi({ hubs: [hub] });

    renderWithApi(
      <PageProvider hubId={hub.id} pageId="missing">
        <Probe />
      </PageProvider>,
      api
    );

    expect((await screen.findByTestId("kind")).textContent).toBe("not_found");
  });

  it("drops the answer for a page that is no longer in the URL", async () => {
    const hub = fakeHub();
    const a = fakePage({ hub_id: hub.id, title: "A" });
    const b = fakePage({ hub_id: hub.id, title: "B" });
    const { api } = signedInFakeApi({ hubs: [hub], pages: [a, b] });
    const realGet = api.pages.get;
    const gateA = deferred<void>();
    api.pages.get = async (hubId, pageId) => {
      if (pageId === a.id) await gateA.promise;
      return realGet(hubId, pageId);
    };

    const { rerenderWithApi } = renderWithApi(
      <PageProvider hubId={hub.id} pageId={a.id}>
        <Probe />
      </PageProvider>,
      api
    );
    await waitFor(() => expect(screen.getByTestId("status").textContent).toBe("loading"));

    rerenderWithApi(
      <PageProvider hubId={hub.id} pageId={b.id}>
        <Probe />
      </PageProvider>
    );
    expect((await screen.findByTestId("title")).textContent).toBe("B");

    // Page A answers late: nothing may change.
    await act(async () => {
      gateA.resolve();
      await Promise.resolve();
    });
    expect(screen.getByTestId("title").textContent).toBe("B");
  });

  it("replace swaps the page in without another load", async () => {
    const hub = fakeHub();
    const page = fakePage({ hub_id: hub.id, title: "Intro" });
    const { api } = signedInFakeApi({ hubs: [hub], pages: [page] });
    const realGet = api.pages.get;
    let gets = 0;
    api.pages.get = async (hubId, pageId) => {
      gets++;
      return realGet(hubId, pageId);
    };

    renderWithApi(
      <PageProvider hubId={hub.id} pageId={page.id}>
        <Probe />
      </PageProvider>,
      api
    );
    expect((await screen.findByTestId("title")).textContent).toBe("Intro");
    expect(gets).toBe(1);

    fireEvent.click(screen.getByText("rename"));
    expect(screen.getByTestId("title").textContent).toBe("Renamed");
    expect(screen.getByTestId("status").textContent).toBe("ready");
    expect(gets).toBe(1);
  });

  it("useActivePage throws unless the page is ready", () => {
    const hub = fakeHub();
    const { api } = signedInFakeApi({ hubs: [hub] });
    const Eager = () => {
      const { page } = useActivePage();
      return <span>{(page as PagePublic).title}</span>;
    };
    expect(() =>
      renderWithApi(
        <PageProvider hubId={hub.id} pageId="p">
          <Eager />
        </PageProvider>,
        api
      )
    ).toThrow(/useActivePage called while the page is "loading"/);
  });
});
