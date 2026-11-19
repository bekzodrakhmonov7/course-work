import { describe, expect, it } from "vitest";
import { fakePage } from "@/lib/api/fake";
import { pageAndPagesUnder, pagePath, pageTree, type PageTreeNode } from "./page-tree";

/** The tree as nested titles, so a test reads like the sidebar. */
function titles(nodes: PageTreeNode[]): unknown[] {
  return nodes.map((n) => (n.children.length ? [n.page.title, titles(n.children)] : n.page.title));
}

describe("pageTree", () => {
  it("puts child pages under their parent page, each level in alphabetical order whatever the letter case", () => {
    const guides = fakePage({ id: "guides", title: "guides" });
    const api = fakePage({ id: "api", title: "API" });
    const zeta = fakePage({ id: "zeta", title: "Zeta", parent_id: "guides" });
    const alpha = fakePage({ id: "alpha", title: "alpha", parent_id: "guides" });
    const deep = fakePage({ id: "deep", title: "Deep", parent_id: "alpha" });
    const beta = fakePage({ id: "beta", title: "Beta" });

    expect(titles(pageTree([zeta, guides, deep, beta, alpha, api]))).toEqual([
      "API",
      "Beta",
      ["guides", [["alpha", ["Deep"]], "Zeta"]],
    ]);
  });

  it("puts a page whose parent page is missing from the list at the top", () => {
    const orphan = fakePage({ title: "Orphan", parent_id: "deleted-meanwhile" });
    const child = fakePage({ title: "Child", parent_id: orphan.id });
    const home = fakePage({ title: "Home" });

    expect(titles(pageTree([child, home, orphan]))).toEqual(["Home", ["Orphan", ["Child"]]]);
  });
});

describe("pagePath", () => {
  const top = fakePage({ title: "Guides" });
  const middle = fakePage({ title: "Backend", parent_id: top.id });
  const deep = fakePage({ title: "Migrations", parent_id: middle.id });
  const pages = [deep, top, middle];

  it("lists the ancestors of a page from the top of the hub", () => {
    expect(pagePath(pages, deep.id).map((p) => p.title)).toEqual(["Guides", "Backend"]);
  });

  it("is empty for a top-level page, a page whose parent page is missing and a page not in the list", () => {
    const orphan = fakePage({ title: "Orphan", parent_id: "deleted-meanwhile" });
    expect(pagePath(pages, top.id)).toEqual([]);
    expect(pagePath([...pages, orphan], orphan.id)).toEqual([]);
    expect(pagePath(pages, "unknown")).toEqual([]);
  });
});

describe("pageAndPagesUnder", () => {
  const guides = fakePage({ id: "guides", title: "Guides" });
  const backend = fakePage({ id: "backend", title: "Backend", parent_id: "guides" });
  const migrations = fakePage({ id: "migrations", title: "Migrations", parent_id: "backend" });
  const frontend = fakePage({ id: "frontend", title: "Frontend", parent_id: "guides" });
  const roadmap = fakePage({ id: "roadmap", title: "Roadmap" });
  const pages = [migrations, roadmap, frontend, guides, backend];

  it("is the page and every page under it, at any depth", () => {
    expect([...pageAndPagesUnder(pages, "guides")].sort()).toEqual(["backend", "frontend", "guides", "migrations"]);
    expect([...pageAndPagesUnder(pages, "backend")].sort()).toEqual(["backend", "migrations"]);
  });

  it("is the page alone when no page stands under it", () => {
    expect([...pageAndPagesUnder(pages, "roadmap")]).toEqual(["roadmap"]);
  });

  it("ends on bad data that loops instead of hanging", () => {
    const a = fakePage({ id: "a", title: "A", parent_id: "b" });
    const b = fakePage({ id: "b", title: "B", parent_id: "a" });
    expect([...pageAndPagesUnder([a, b], "a")].sort()).toEqual(["a", "b"]);
  });
});
