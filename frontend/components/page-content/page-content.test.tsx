import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, screen, waitFor } from "@testing-library/react";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { fakeHub, fakeMembership, fakePage, fakeUser } from "@/lib/api/fake";
import type { AttachmentPublic } from "@/lib/api";
import { PageContent } from "./page-content";

const HUB = "hub-1";
const PAGE = "page-1";

function setup(html: string, attachments: AttachmentPublic[] = []) {
  const hub = fakeHub({ id: HUB });
  const page = fakePage({ id: PAGE, hub_id: HUB, content: html, attachments });
  const reader = fakeUser({ email: "me@example.com" });
  const { api } = signedInFakeApi({
    currentUser: reader,
    hubs: [hub],
    members: [fakeMembership(HUB, reader.id)],
    pages: [page],
    attachments,
  });
  return renderWithApi(
    <PageContent html={html} hubId={HUB} pageId={PAGE} attachments={attachments}>
      <h1>Header slot</h1>
    </PageContent>,
    api
  );
}

afterEach(cleanup);

describe("PageContent", () => {
  it("renders the body with heading ids that the TOC links resolve to", () => {
    setup("<h2>Getting Started</h2><p>Body text</p><h3>Getting Started</h3>");
    const links = screen.getAllByRole("link");
    expect(links.map((a) => a.getAttribute("href"))).toEqual(["#getting-started", "#getting-started-2"]);
    for (const link of links) {
      const id = (link.getAttribute("href") ?? "").slice(1);
      const target = document.getElementById(id);
      expect(target).not.toBeNull();
      expect(target?.textContent).toBe("Getting Started");
    }
    expect(screen.getByText("Body text")).toBeTruthy();
  });

  it("indents TOC entries by heading level", () => {
    setup("<h1>Top</h1><h2>Second</h2><h3>Third</h3>");
    const [top, second, third] = screen.getAllByRole("link") as HTMLElement[];
    expect(top.style.paddingLeft).toBe("0px");
    expect(second.style.paddingLeft).toBe("12px");
    expect(third.style.paddingLeft).toBe("24px");
  });

  it("renders the header slot above the body", () => {
    setup("<p>Body</p>");
    const header = screen.getByRole("heading", { name: "Header slot" });
    const body = screen.getByText("Body");
    expect(header.compareDocumentPosition(body) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("shows no table of contents when the page has no headings", () => {
    setup("<p>Just a paragraph</p>");
    expect(screen.queryByText("On this page")).toBeNull();
    expect(screen.queryAllByRole("link")).toEqual([]);
  });

  it("says so when the page has no content", () => {
    setup("");
    expect(screen.getByText("No content yet.")).toBeTruthy();
  });

  it("brings attachment references in the body to life", async () => {
    const attachment: AttachmentPublic = {
      id: "att-1",
      page_id: PAGE,
      filename: "shot.png",
      content_type: "image/png",
      file_size: 10,
      created_by_id: null,
      created_at: "",
      updated_at: "",
      is_image: true,
      is_searchable: false,
      version_count: 1,
      current_version_number: 1,
      index_status: null,
    };
    // jsdom makes no object URLs of its own.
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:test/shot"), revokeObjectURL: vi.fn() });
    setup('<p><img src="attachment:att-1" alt="shot"></p>', [attachment]);
    await waitFor(() => {
      const img = screen.getByAltText("shot");
      expect(img.getAttribute("src")).toBe("blob:test/shot");
    });
  });
});
