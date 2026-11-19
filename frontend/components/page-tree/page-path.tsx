"use client";

import { Fragment } from "react";
import Link from "next/link";
import { Icon } from "@/components/ui/icon";
import { pagePath, type TreePage } from "@/lib/page-tree";

/**
 * The path to a page from the top of the hub, each step a link to an
 * ancestor; shown above the page's title. A top-level page has none.
 */
export function PagePath({ hubId, pages, pageId }: { hubId: string; pages: readonly TreePage[]; pageId: string }) {
  const path = pagePath(pages, pageId);
  if (path.length === 0) return null;
  return (
    <nav aria-label="Page path" className="mb-2 flex flex-wrap items-center gap-1 text-[13px] text-[#737686]">
      {path.map((page, i) => (
        <Fragment key={page.id}>
          {i > 0 && <Icon name="chevron_right" className="text-[14px]" />}
          <Link
            href={`/hubs/${hubId}/pages/${page.id}`}
            title={page.title}
            className="max-w-[16rem] truncate hover:text-[#2563EB] hover:underline"
          >
            {page.title}
          </Link>
        </Fragment>
      ))}
    </nav>
  );
}
