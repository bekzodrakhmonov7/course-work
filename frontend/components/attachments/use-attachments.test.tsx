import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, waitFor } from "@testing-library/react";
import { useEffect, useState } from "react";
import type { AttachmentPublic } from "@/lib/api";
import { fakeHub, fakeMembership, fakePage, fakeUser, type FakeApi } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
import { hubAccessRequired } from "@/test/refusals";
import { useAttachments } from "./use-attachments";

const HUB = "hub-1";
const PAGE = "page-1";

function attachment(overrides: Partial<AttachmentPublic>): AttachmentPublic {
  return {
    id: "att-1",
    page_id: PAGE,
    filename: "file.bin",
    content_type: "application/octet-stream",
    file_size: 1,
    created_by_id: null,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    is_image: false,
    is_searchable: true,
    version_count: 1,
    current_version_number: 1,
    index_status: null,
    ...overrides,
  };
}

const IMAGE = attachment({ id: "img-1", filename: "pic.png", content_type: "image/png", is_image: true });
const DOC = attachment({ id: "doc-1", filename: "report.pdf", content_type: "application/pdf" });

function Content({
  html,
  attachments,
  mountAfterMs,
}: {
  html: string;
  attachments: AttachmentPublic[];
  /** Renders a stand-in first and the container later, like the reader's skeleton. */
  mountAfterMs?: number;
}) {
  const ref = useAttachments({ hubId: HUB, pageId: PAGE, attachments });
  const [mounted, setMounted] = useState(mountAfterMs === undefined);
  useEffect(() => {
    if (mountAfterMs === undefined) return;
    const t = setTimeout(() => setMounted(true), mountAfterMs);
    return () => clearTimeout(t);
  }, [mountAfterMs]);
  if (!mounted) return <div data-testid="skeleton" />;
  return <div ref={ref} data-testid="content" dangerouslySetInnerHTML={{ __html: html }} />;
}

function setup(seedAttachments: AttachmentPublic[] = [IMAGE, DOC]): FakeApi {
  const hub = fakeHub({ id: HUB });
  const page = fakePage({ id: PAGE, hub_id: HUB, attachments: seedAttachments });
  // The bytes are for members of the hub only, so the reader is one.
  const reader = fakeUser({ email: "me@example.com" });
  const { api } = signedInFakeApi({
    currentUser: reader,
    hubs: [hub],
    members: [fakeMembership(HUB, reader.id)],
    pages: [page],
    attachments: seedAttachments,
  });
  return api;
}

/** The object URLs made so far, in order: jsdom makes none of its own. */
let objectUrls: { url: string; blob: Blob }[] = [];
let revokedUrls: string[] = [];

/** The `src` an image reference is given once its bytes have been fetched. */
function shownSrc(container: HTMLElement): string | null {
  return content(container)?.querySelector("img")?.getAttribute("src") ?? null;
}

function content(container: HTMLElement) {
  return container.querySelector<HTMLElement>('[data-testid="content"]')!;
}

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
  objectUrls = [];
  revokedUrls = [];
  Object.assign(URL, {
    createObjectURL: (blob: Blob) => {
      const url = `blob:test/${objectUrls.length + 1}`;
      objectUrls.push({ url, blob });
      return url;
    },
    revokeObjectURL: (url: string) => void revokedUrls.push(url),
  });
});

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.restoreAllMocks();
});

describe("useAttachments", () => {
  it("fetches an image's bytes with the session and shows them from an object URL", async () => {
    const api = setup();
    const download = vi.spyOn(api.attachments, "download");
    const { container } = renderWithApi(
      <Content html='<img src="attachment:img-1"><img src="attachment:img-1">' attachments={[IMAGE, DOC]} />,
      api
    );
    await waitFor(() => expect(shownSrc(container)).toBe("blob:test/1"));
    const img = content(container).querySelector("img")!;
    expect(img.getAttribute("alt")).toBe("pic.png");
    expect(img.hasAttribute("data-unavailable")).toBe(false);
    // One request for the bytes, through the route that checks the session and membership.
    expect(download).toHaveBeenCalledTimes(1);
    expect(download).toHaveBeenCalledWith(HUB, PAGE, "img-1");
    expect(objectUrls[0].blob.type).toBe("image/png");
  });

  it("shows no image to someone who is no longer a member of the hub", async () => {
    const api = setup();
    api.state.members = [];
    api.refuse("attachments.download", hubAccessRequired());
    const { container } = renderWithApi(
      <Content html='<img src="attachment:img-1">' attachments={[IMAGE, DOC]} />,
      api
    );
    await waitFor(() => {
      expect(content(container).querySelector("img")?.getAttribute("data-unavailable")).toBe("true");
    });
    expect(shownSrc(container)).toBe("attachment:img-1");
    expect(objectUrls).toEqual([]);
  });

  it("lets go of the images it fetched once the content is no longer shown", async () => {
    const api = setup();
    const { container, unmount } = renderWithApi(
      <Content html='<img src="attachment:img-1">' attachments={[IMAGE, DOC]} />,
      api
    );
    await waitFor(() => expect(shownSrc(container)).toBe("blob:test/1"));

    unmount();

    expect(revokedUrls).toEqual(["blob:test/1"]);
  });

  it("attaches to a container that mounts after the first render, with no change in inputs", async () => {
    const api = setup();
    const { container } = renderWithApi(
      <Content html='<img src="attachment:img-1">' attachments={[IMAGE, DOC]} mountAfterMs={150} />,
      api
    );
    // Let the signed-in api arrive while only the skeleton is on screen.
    await waitFor(() => expect(container.querySelector('[data-testid="skeleton"]')).not.toBeNull());
    await waitFor(() => expect(shownSrc(container)).toBe("blob:test/1"));
  });

  it("resolves an image that appears in the container later, without any revision bump", async () => {
    const api = setup();
    const { container } = renderWithApi(<Content html="<p>text</p>" attachments={[IMAGE, DOC]} />, api);
    await waitFor(() => expect(content(container).textContent).toBe("text"));

    act(() => {
      content(container).insertAdjacentHTML("beforeend", '<img src="attachment:img-1">');
    });
    await waitFor(() => expect(shownSrc(container)).toBe("blob:test/1"));
  });

  it("marks an image reference to a file attachment unavailable, and leaves a file link to it alone", async () => {
    const api = setup();
    const download = vi.spyOn(api.attachments, "download");
    const { container } = renderWithApi(
      <Content
        html='<img src="attachment:doc-1"><a href="attachment:doc-1">report.pdf</a>'
        attachments={[IMAGE, DOC]}
      />,
      api
    );
    await waitFor(() => {
      expect(content(container).querySelector("img")?.getAttribute("data-unavailable")).toBe("true");
    });
    // The reference stays as it is, a document is given no URL, and it is not asked for again.
    expect(content(container).querySelector("img")?.getAttribute("src")).toBe("attachment:doc-1");
    await new Promise((r) => setTimeout(r, 120));
    expect(download).toHaveBeenCalledTimes(1);
    expect(objectUrls).toEqual([]);
    expect(content(container).querySelector("a")?.hasAttribute("data-unavailable")).toBe(false);
  });

  it("leaves a file link's href as the attachment reference and adds no handshake attributes", async () => {
    const api = setup();
    const download = vi.spyOn(api.attachments, "download");
    const { container } = renderWithApi(
      <Content html='<a href="attachment:doc-1">report.pdf</a>' attachments={[IMAGE, DOC]} />,
      api
    );
    await waitFor(() => expect(content(container).querySelector("a")).not.toBeNull());
    // Give any scheduled scan time to run.
    await new Promise((r) => setTimeout(r, 120));
    const anchor = content(container).querySelector("a")!;
    expect(anchor.getAttribute("href")).toBe("attachment:doc-1");
    expect(anchor.hasAttribute("data-attachment-id")).toBe(false);
    expect(anchor.hasAttribute("download")).toBe(false);
    // A file link's bytes are not fetched until it is clicked.
    expect(download).not.toHaveBeenCalled();
  });

  it("downloads a file attachment on click, through the api and a blob download", async () => {
    const api = setup();
    const download = vi.spyOn(api.attachments, "download");
    const anchorClick = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});

    const { container } = renderWithApi(
      <Content html='<a href="attachment:doc-1">report.pdf</a>' attachments={[IMAGE, DOC]} />,
      api
    );
    await waitFor(() => expect(content(container).querySelector("a")).not.toBeNull());
    await new Promise((r) => setTimeout(r, 120));

    const anchor = content(container).querySelector("a")!;
    const event = new MouseEvent("click", { bubbles: true, cancelable: true });
    const notCancelled = anchor.dispatchEvent(event);
    expect(notCancelled).toBe(false);

    await waitFor(() => expect(download).toHaveBeenCalledWith(HUB, PAGE, "doc-1"));
    await waitFor(() => expect(anchorClick).toHaveBeenCalled());
    expect(objectUrls[0].blob).toBeInstanceOf(Blob);
    expect(revokedUrls).toEqual([objectUrls[0].url]);
  });

  it("marks references the page does not own as unavailable without calling the api", async () => {
    const api = setup();
    const download = vi.spyOn(api.attachments, "download");
    const { container } = renderWithApi(
      <Content
        html='<img src="attachment:other-img"><a href="attachment:other-doc">gone.pdf</a>'
        attachments={[IMAGE, DOC]}
      />,
      api
    );
    await waitFor(() => {
      expect(content(container).querySelector("img")?.getAttribute("data-unavailable")).toBe("true");
      expect(content(container).querySelector("a")?.getAttribute("data-unavailable")).toBe("true");
    });
    const anchor = content(container).querySelector("a")!;
    expect(anchor.textContent).toBe("gone.pdf");
    fireEvent.click(anchor);
    await new Promise((r) => setTimeout(r, 50));
    expect(download).not.toHaveBeenCalled();
  });

  it("shows an image and a file link as unavailable once their attachment leaves the page's list", async () => {
    const api = setup([IMAGE, DOC]);
    const html = '<img src="attachment:img-1"><a href="attachment:doc-1">report.pdf</a>';
    const { container, rerenderWithApi } = renderWithApi(<Content html={html} attachments={[IMAGE, DOC]} />, api);
    await waitFor(() => expect(shownSrc(container)).toBe("blob:test/1"));

    rerenderWithApi(<Content html={html} attachments={[]} />);

    await waitFor(() => {
      const img = content(container).querySelector("img")!;
      expect(img.getAttribute("data-unavailable")).toBe("true");
      // The deleted image is no longer shown: the element points at the reference again.
      expect(img.getAttribute("src")).toBe("attachment:img-1");
      expect(content(container).querySelector("a")?.getAttribute("data-unavailable")).toBe("true");
    });
  });

  it("recovers an image once its attachment joins the page's list", async () => {
    const api = setup([IMAGE, DOC]);
    const { container, rerenderWithApi } = renderWithApi(
      <Content html='<img src="attachment:img-1">' attachments={[DOC]} />,
      api
    );
    await waitFor(() => {
      expect(content(container).querySelector("img")?.getAttribute("data-unavailable")).toBe("true");
    });
    rerenderWithApi(<Content html='<img src="attachment:img-1">' attachments={[IMAGE, DOC]} />);
    await waitFor(() => {
      const img = content(container).querySelector("img")!;
      expect(img.getAttribute("src")).toBe("blob:test/1");
      expect(img.hasAttribute("data-unavailable")).toBe(false);
    });
  });
});
