"use client";

import type { ReactNode } from "react";
import { Icon } from "@/components/ui/icon";
import type { PageTreeNode, TreePage } from "@/lib/page-tree";

/** Indentation per level, up to a depth after which deeper levels stand at the same indentation, so any depth fits. */
const INDENT_PX = 10;
const MAX_INDENTED_DEPTH = 5;

export interface PageTreeProps<P extends TreePage> {
  nodes: PageTreeNode<P>[];
  /** Which branches are open is the caller's state: the sidebar keeps its own, a picker its own. */
  isOpen: (pageId: string) => boolean;
  onToggle: (pageId: string) => void;
  /** The row of one page beside its toggle: a link in the sidebar. It should cut a long title short. */
  renderPage: (page: P) => ReactNode;
}

/**
 * The page tree as nested lists. A branch with child pages has a toggle that
 * opens and closes it; a page without child pages has none.
 */
export function PageTree<P extends TreePage>(props: PageTreeProps<P>) {
  return <Level {...props} depth={0} />;
}

function Level<P extends TreePage>({ nodes, depth, ...props }: PageTreeProps<P> & { depth: number }) {
  return (
    <ul>
      {nodes.map(({ page, children }) => {
        const open = children.length > 0 && props.isOpen(page.id);
        return (
          <li key={page.id}>
            <div
              className="flex items-center min-w-0"
              style={{ paddingLeft: Math.min(depth, MAX_INDENTED_DEPTH) * INDENT_PX }}
            >
              {children.length > 0 ? (
                <button
                  type="button"
                  onClick={() => props.onToggle(page.id)}
                  aria-expanded={open}
                  aria-label={`Child pages of ${page.title}`}
                  className="p-0.5 text-fg-muted hover:bg-surface-muted rounded transition-colors shrink-0"
                >
                  <Icon name={open ? "expand_more" : "chevron_right"} className="text-[14px]" />
                </button>
              ) : (
                // Keeps the titles of one level aligned whether or not a page has a toggle.
                <span className="w-[18px] shrink-0" />
              )}
              <div className="flex-1 min-w-0">{props.renderPage(page)}</div>
            </div>
            {open && <Level {...props} nodes={children} depth={depth + 1} />}
          </li>
        );
      })}
    </ul>
  );
}
