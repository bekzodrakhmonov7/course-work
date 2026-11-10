import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, waitFor } from "@testing-library/react";
import { useEffect, useState } from "react";
import type { AttachmentPublic } from "@/lib/api";
import { fakeHub, fakePage, type FakeApi } from "@/lib/api/fake";
import { renderWithApi, signedInFakeApi } from "@/test/render-with-api";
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
  const { api } = signedInFakeApi({ hubs: [hub], pages: [page], attachments: seedAttachments });
  return api;
}

function content(container: HTMLElement) {
  return container.querySelector<HTMLElement>('[data-testid="content"]')!;
}

beforeEach(() => {
  vi.spyOn(console, "error").mockImplementation(() => {});
});

afterEach(() => {
  cleanup();
  localStorage.clear();
  vi.restoreAllMocks();
});

describe("useAttachments", () => {
  it("resolves an image reference to the signed link the adapter returns", async () => {
    const api = setup();
    const { container } = renderWithApi(
      <Content html='<img src="attachment:img-1">' attachments={[IMAGE, DOC]} />,
      api
    );
    await waitFor(() => {
      expect(content(container).querySelector("img")?.getAttribute("src")).toBe("blob:fake/img-1");
    });
    const img = content(container).querySelector("img")!;
    expect(img.getAttribute("alt")).toBe("pic.png");
    expect(img.hasAttribute("data-unavailable")).toBe(false);
  });

  it("attaches to a container that mounts after the first render, with no change in inputs", async () => {
    const api = setup();
    const { container } = renderWithApi(
      <Content html='<img src="attachment:img-1">' attachments={[IMAGE, DOC]} mountAfterMs={150} />,
      api
    );
    // Let the signed-in api arrive while only the skeleton is on screen.
    await waitFor(() => expect(container.querySelector('[data-testid="skeleton"]')).not.toBeNull());
    await waitFor(() => {
      expect(content(container)?.querySelector("img")?.getAttribute("src")).toBe("blob:fake/img-1");
    });
  });

  it("resolves an image that appears in the container later, without any revision bump", async () => {
    const api = setup();
    const { container } = renderWithApi(<Content html="<p>text</p>" attachments={[IMAGE, DOC]} />, api);
    await waitFor(() => expect(content(container).textContent).toBe("text"));

    act(() => {
      content(container).insertAdjacentHTML("beforeend", '<img src="attachment:img-1">');
    });
    await waitFor(() => {
      expect(content(container).querySelector("img")?.getAttribute("src")).toBe("blob:fake/img-1");
    });
  });

  it("marks an image reference to a file attachment unavailable, and leaves a file link to it alone", async () => {
    const api = setup();
    const signedUrl = vi.spyOn(api.attachments, "signedUrl");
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
    // The reference stays as it is, and the refusal is not asked for again.
    expect(content(container).querySelector("img")?.getAttribute("src")).toBe("attachment:doc-1");
    await new Promise((r) => setTimeout(r, 120));
    expect(signedUrl).toHaveBeenCalledTimes(1);
    expect(content(container).querySelector("a")?.hasAttribute("data-unavailable")).toBe(false);
  });

  it("leaves a file link's href as the attachment reference and adds no handshake attributes", async () => {
    const api = setup();
    const signedUrl = vi.spyOn(api.attachments, "signedUrl");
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
    expect(signedUrl).not.toHaveBeenCalled();
  });

  it("downloads a file attachment on click, through the api and a blob download", async () => {
    const api = setup();
    const download = vi.spyOn(api.attachments, "download");
    const createObjectURL = vi.fn(() => "blob:local");
    const revokeObjectURL = vi.fn();
    Object.assign(URL, { createObjectURL, revokeObjectURL });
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
    const [blob] = createObjectURL.mock.calls[0] as unknown as [Blob];
    expect(blob).toBeInstanceOf(Blob);
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:local");
  });

  it("marks references the page does not own as unavailable without calling the api", async () => {
    const api = setup();
    const signedUrl = vi.spyOn(api.attachments, "signedUrl");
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
    expect(signedUrl).not.toHaveBeenCalled();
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
      expect(img.getAttribute("src")).toBe("blob:fake/img-1");
      expect(img.hasAttribute("data-unavailable")).toBe(false);
    });
  });
});
