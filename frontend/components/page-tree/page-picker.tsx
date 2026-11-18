"use client";

import { useId, useMemo, useState, type ReactNode } from "react";
import { FormModal } from "@/components/ui/form-modal";
import { cn } from "@/lib/utils";
import { pagePath, pageTree, type TreePage } from "@/lib/page-tree";
import { PageTree } from "./page-tree";
import { useOpenBranches } from "./use-open-branches";

export interface PagePickerProps {
  /** The dialog's title, e.g. "Choose where the page stands". */
  title: string;
  /** The hub's pages; the picker shows them as the page tree. */
  pages: readonly TreePage[];
  /** Where the page stands now: a parent page's id, or null for the top of the hub. Marked, and chosen at first. */
  current: string | null;
  /** Pages shown but not offered. */
  disabled?: ReadonlySet<string>;
  /** Takes the place chosen: a parent page's id, or null for the top of the hub. Throw to show the refusal in the picker; return to close it. */
  onPick: (parentId: string | null) => void | Promise<void>;
  onClose: () => void;
  /** Said above the tree, e.g. how many pages move. */
  note?: ReactNode;
  submitLabel?: string;
  pendingLabel?: string;
}

/**
 * A dialog in which a person picks a place in the hub: the top of the hub,
 * the first choice, or a page of the page tree. Every place is a radio button
 * of one group, so the keyboard moves between them with the arrow keys, a
 * branch opens and closes from its toggle, and Enter confirms. Mount it only
 * while open; the choice resets by unmounting.
 */
export function PagePicker({
  title,
  pages,
  current,
  disabled,
  onPick,
  onClose,
  note,
  submitLabel = "Choose",
  pendingLabel = "Saving...",
}: PagePickerProps) {
  const group = useId();
  const tree = useMemo(() => pageTree(pages), [pages]);
  const [chosen, setChosen] = useState(current);
  // The path to the current place starts open, the place itself too, so it shows where the page stands.
  const branches = useOpenBranches(() => (current ? [...pagePath(pages, current).map((p) => p.id), current] : []));

  /** The radio button of one place: `id` is a parent page's id, or null for the top of the hub. */
  function placeRadio(id: string | null, label: string, isDisabled = false) {
    return (
      <label
        className={cn(
          "flex items-center gap-2 rounded px-1.5 py-1 text-[13px] min-w-0",
          isDisabled ? "text-[#C3C6D7]" : "text-[#0B1C30] hover:bg-[#EAEDFF] cursor-pointer"
        )}
        title={label}
      >
        <input
          type="radio"
          name={group}
          checked={chosen === id}
          disabled={isDisabled}
          onChange={() => setChosen(id)}
          className="accent-[#2563EB] shrink-0"
        />
        <span className="truncate">{label}</span>
        {/* The space makes the radio's name "<title> (current place)"; on screen the flex gap sets the two apart. */}
        {id === current && (
          <>
            {" "}
            <span className="shrink-0 text-[11px] text-[#737686]">(current place)</span>
          </>
        )}
      </label>
    );
  }

  return (
    <FormModal
      title={title}
      isOpen
      onClose={onClose}
      onSubmit={() => onPick(chosen)}
      submitLabel={submitLabel}
      pendingLabel={pendingLabel}
    >
      {note}
      <div className="max-h-[50vh] overflow-y-auto">
        <div className="pl-[18px]">{placeRadio(null, "Top of the hub")}</div>
        <PageTree
          nodes={tree}
          isOpen={branches.isOpen}
          onToggle={branches.toggle}
          renderPage={(page) => placeRadio(page.id, page.title, disabled?.has(page.id))}
        />
      </div>
    </FormModal>
  );
}
