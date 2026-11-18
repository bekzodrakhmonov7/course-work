import "@/test/dialog-polyfills";
import "@/test/tiptap-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { fakeHub, fakeMembership, fakePage } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { WikiProviders } from "@/components/shell";
import HubLayout from "../../../layout";
import PageLayout from "../layout";
import PageEditorPage from "./page";

const params: { hubId?: string; pageId?: string } = {};
const push = vi.fn();
vi.mock("next/navigation", () => ({
  useParams: () => params,
  usePathname: () => `/hubs/${params.hubId}/pages/${params.pageId}/edit`,
  useRouter: () => ({ push, replace: vi.fn(), back: vi.fn() }),
  useSearchParams: () => new URLSearchParams(),
}));

afterEach(() => {
  cleanup();
  localStorage.clear();
  push.mockClear();
});

describe("saving a page that was deleted meanwhile", () => {
  it("keeps the editor open with the text and says the page may have been deleted", async () => {
    const hub = fakeHub({ name: "Docs" });
    const page = fakePage({ hub_id: hub.id, title: "Doc", content: "<p>my words</p>" });
    params.hubId = hub.id;
    params.pageId = page.id;
    const { api, user } = signedInFakeApi({ hubs: [hub], pages: [page] });
    api.state.members.push(fakeMembership(hub.id, user.id, "admin"));
    renderWithApi(
      <WikiProviders>
        <HubLayout>
          <PageLayout>
            <PageEditorPage />
          </PageLayout>
        </HubLayout>
      </WikiProviders>,
      api
    );
    const title = (await screen.findByPlaceholderText("Page title")) as HTMLInputElement;
    fireEvent.change(title, { target: { value: "Doc, edited" } });
    // Someone deletes the page while it is open here.
    await api.pages.remove(hub.id, page.id);

    fireEvent.click(screen.getByRole("button", { name: /Save$/ }));

    expect(
      await screen.findByText("This page is no longer available and may have been deleted. Copy your text before leaving.")
    ).toBeTruthy();
    expect(title.value).toBe("Doc, edited");
    expect(document.body.textContent).toContain("my words");
    expect(push).not.toHaveBeenCalled();
  });
});
