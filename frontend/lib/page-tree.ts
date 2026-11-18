import type { PagePublic } from "@/lib/api";

/** What the page tree needs of a page. */
export type TreePage = Pick<PagePublic, "id" | "parent_id" | "title">;

/** A page in the page tree with its child pages, in alphabetical order of title. */
export interface PageTreeNode<P extends TreePage = PagePublic> {
  page: P;
  children: PageTreeNode<P>[];
}

const byTitle = new Intl.Collator(undefined, { sensitivity: "base" });

/**
 * The page tree of a hub from the flat list of its pages: child pages under
 * their parent page, each level in alphabetical order of title whatever the
 * letter case.
 */
export function pageTree<P extends TreePage>(pages: readonly P[]): PageTreeNode<P>[] {
  const nodes = new Map(pages.map((page) => [page.id, { page, children: [] as PageTreeNode<P>[] }]));
  const top: PageTreeNode<P>[] = [];
  for (const node of nodes.values()) {
    const parent = node.page.parent_id ? nodes.get(node.page.parent_id) : undefined;
    (parent ? parent.children : top).push(node);
  }
  const sort = (level: PageTreeNode<P>[]) => {
    level.sort((a, b) => byTitle.compare(a.page.title, b.page.title));
    level.forEach((node) => sort(node.children));
  };
  sort(top);
  return top;
}

/**
 * The path to a page: its ancestors from the top of the hub down to its
 * parent page. Empty for a top-level page; it stops where a parent page is
 * missing from the list, as the page tree puts such a page at the top.
 */
export function pagePath<P extends TreePage>(pages: readonly P[], pageId: string): P[] {
  const byId = new Map(pages.map((page) => [page.id, page]));
  const path: P[] = [];
  let parent = byId.get(pageId)?.parent_id;
  // The server refuses a cycle; the guard only keeps bad data from hanging the page.
  while (parent && byId.has(parent) && !path.some((p) => p.id === parent)) {
    const page = byId.get(parent)!;
    path.unshift(page);
    parent = page.parent_id;
  }
  return path;
}
