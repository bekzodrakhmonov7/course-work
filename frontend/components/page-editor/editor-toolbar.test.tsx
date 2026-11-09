import "@/test/tiptap-polyfills";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { Editor } from "@tiptap/core";
import { editorExtensions } from "@/components/page-content";
import { EditorToolbar } from "./editor-toolbar";

let editor: Editor | null = null;

function makeEditor(content = "<p>hello</p>") {
  const element = document.createElement("div");
  document.body.appendChild(element);
  editor = new Editor({ element, extensions: editorExtensions(), content });
  return editor;
}

function renderToolbar(ed: Editor, props: Partial<Parameters<typeof EditorToolbar>[0]> = {}) {
  const onLink = vi.fn();
  const onAttach = vi.fn();
  render(<EditorToolbar editor={ed} onLink={onLink} onAttach={onAttach} canAttach {...props} />);
  return { onLink, onAttach };
}

const button = (title: string) => screen.getByTitle<HTMLButtonElement>(title);
const isPressed = (title: string) => button(title).getAttribute("aria-pressed") === "true";

afterEach(() => {
  cleanup();
  editor?.destroy();
  editor = null;
  document.body.innerHTML = "";
});

describe("EditorToolbar", () => {
  it("bold button toggles the bold mark and shows as active", () => {
    const ed = makeEditor();
    renderToolbar(ed);
    expect(isPressed("Bold")).toBe(false);

    act(() => {
      fireEvent.click(button("Bold"));
    });
    expect(ed.isActive("bold")).toBe(true);
    expect(isPressed("Bold")).toBe(true);

    act(() => {
      fireEvent.click(button("Bold"));
    });
    expect(ed.isActive("bold")).toBe(false);
    expect(isPressed("Bold")).toBe(false);
  });

  it("heading 2 is active while the cursor is inside an h2, and only then", () => {
    const ed = makeEditor("<h2>Title</h2><p>body</p>");
    renderToolbar(ed);

    act(() => {
      ed.commands.setTextSelection(2); // inside "Title"
    });
    expect(isPressed("Heading 2")).toBe(true);
    expect(isPressed("Heading 1")).toBe(false);
    expect(isPressed("Heading 3")).toBe(false);

    act(() => {
      ed.commands.setTextSelection(ed.state.doc.content.size - 2); // inside "body"
    });
    expect(isPressed("Heading 2")).toBe(false);
  });

  it("attach button is disabled with a hint until the page is saved", () => {
    const ed = makeEditor();
    const { onAttach } = renderToolbar(ed, { canAttach: false });
    const attach = button("Save the page first to attach files");
    expect(attach.disabled).toBe(true);
    fireEvent.click(attach);
    expect(onAttach).not.toHaveBeenCalled();
    expect(screen.queryByTitle("Attach file")).toBeNull();
  });

  it("attach button calls onAttach once attaching is possible", () => {
    const ed = makeEditor();
    const { onAttach } = renderToolbar(ed, { canAttach: true });
    const attach = button("Attach file");
    expect(attach.disabled).toBe(false);
    fireEvent.click(attach);
    expect(onAttach).toHaveBeenCalledTimes(1);
  });

  it("link button calls onLink and shows active while the cursor is in a link", () => {
    const ed = makeEditor('<p><a href="https://example.com">site</a> plain</p>');
    const { onLink } = renderToolbar(ed);

    fireEvent.click(button("Link"));
    expect(onLink).toHaveBeenCalledTimes(1);

    act(() => {
      ed.commands.setTextSelection(2); // inside "site"
    });
    expect(isPressed("Link")).toBe(true);

    act(() => {
      ed.commands.setTextSelection(ed.state.doc.content.size - 1); // inside "plain"
    });
    expect(isPressed("Link")).toBe(false);
  });
});
