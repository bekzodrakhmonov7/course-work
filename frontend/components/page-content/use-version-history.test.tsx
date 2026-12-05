import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { fakeHub, fakePage, fakeVersion } from "@/lib/api/fake";
import type { PagePublic, PageVersionPublic } from "@/lib/api";
import { useVersionHistory } from "./use-version-history";

const HUB = "hub-1";
const PAGE = "page-1";

function Probe({ onRestored }: { onRestored?: (p: PagePublic) => void }) {
  const history = useVersionHistory({ hubId: HUB, pageId: PAGE, onRestored });
  return (
    <div>
      <span data-testid="open">{String(history.open)}</span>
      <span data-testid="loading">{String(history.loading)}</span>
      <span data-testid="versions">{history.versions.map((v) => `v${v.version_number}`).join(",")}</span>
      <span data-testid="viewing">{history.viewing ? `v${history.viewing.version_number}` : "latest"}</span>
      <span data-testid="error">{history.error ?? ""}</span>
      <button onClick={() => history.setOpen(true)}>open</button>
      <button onClick={() => history.setOpen(false)}>close</button>
      {history.versions.map((v) => (
        <button key={v.id} onClick={() => history.view(v)}>
          pick v{v.version_number}
        </button>
      ))}
      <button onClick={() => history.view(null)}>back</button>
      <button onClick={() => void history.restore()}>restore</button>
      <button onClick={() => history.view({ ...history.versions[0], id: "missing" } as PageVersionPublic)}>
        pick missing
      </button>
    </div>
  );
}

function setup(onRestored?: (p: PagePublic) => void) {
  const hub = fakeHub({ id: HUB });
  const page = fakePage({ id: PAGE, hub_id: HUB, title: "Now", content: "<p>now</p>", latest_version_number: 2 });
  const versions = [
    fakeVersion({ id: "v1", page_id: PAGE, version_number: 1, title: "Then", content: "<p>then</p>", is_latest: false }),
    fakeVersion({ id: "v2", page_id: PAGE, version_number: 2, title: "Now", content: "<p>now</p>", is_latest: true }),
  ];
  const { api } = signedInFakeApi({ hubs: [hub], pages: [page], versions });
  const view = renderWithApi(<Probe onRestored={onRestored} />, api);
  return { api, ...view };
}

afterEach(cleanup);

describe("useVersionHistory", () => {
  it("loads the versions when the dropdown opens", async () => {
    setup();
    expect(screen.getByTestId("versions").textContent).toBe("");
    fireEvent.click(screen.getByText("open"));
    expect(screen.getByTestId("open").textContent).toBe("true");
    await waitFor(() => expect(screen.getByTestId("versions").textContent).toBe("v1,v2"));
    expect(screen.getByTestId("loading").textContent).toBe("false");
  });

  it("tracks the version being viewed, closes the dropdown, and goes back to latest", async () => {
    setup();
    fireEvent.click(screen.getByText("open"));
    await screen.findByText("pick v1");
    fireEvent.click(screen.getByText("pick v1"));
    expect(screen.getByTestId("viewing").textContent).toBe("v1");
    expect(screen.getByTestId("open").textContent).toBe("false");
    fireEvent.click(screen.getByText("back"));
    expect(screen.getByTestId("viewing").textContent).toBe("latest");
  });

  it("restores the viewed version as a new version and reports the page", async () => {
    const onRestored = vi.fn();
    const { api } = setup(onRestored);
    // The server writes version 3 with version 1's title and text, and answers with the page.
    const restore = vi.spyOn(api.pages, "restoreVersion").mockImplementation(async () => {
      api.state.versions.push(fakeVersion({ page_id: PAGE, version_number: 3, title: "Then", content: "<p>then</p>" }));
      return { ...api.state.pages[0], title: "Then", content: "<p>then</p>", latest_version_number: 3 };
    });
    fireEvent.click(screen.getByText("open"));
    await screen.findByText("pick v1");
    fireEvent.click(screen.getByText("pick v1"));
    fireEvent.click(screen.getByText("restore"));
    await waitFor(() => expect(onRestored).toHaveBeenCalledTimes(1));
    expect(restore).toHaveBeenCalledWith(HUB, PAGE, "v1");
    const restored: PagePublic = onRestored.mock.calls[0][0];
    expect(restored.title).toBe("Then");
    expect(restored.latest_version_number).toBe(3);
    expect(screen.getByTestId("viewing").textContent).toBe("latest");
    // The next open sees the new version.
    fireEvent.click(screen.getByText("open"));
    await waitFor(() => expect(screen.getByTestId("versions").textContent).toBe("v1,v2,v3"));
  });

  it("surfaces a failed restore and keeps viewing", async () => {
    const onRestored = vi.fn();
    setup(onRestored);
    fireEvent.click(screen.getByText("open"));
    await screen.findByText("pick v1");
    fireEvent.click(screen.getByText("pick missing"));
    fireEvent.click(screen.getByText("restore"));
    await waitFor(() => expect(screen.getByTestId("error").textContent).toBe("Version not found"));
    expect(onRestored).not.toHaveBeenCalled();
    expect(screen.getByTestId("viewing").textContent).toBe("v1");
  });

  it("does nothing on restore while viewing the latest", async () => {
    const onRestored = vi.fn();
    setup(onRestored);
    fireEvent.click(screen.getByText("restore"));
    await new Promise((r) => setTimeout(r, 0));
    expect(onRestored).not.toHaveBeenCalled();
  });
});
