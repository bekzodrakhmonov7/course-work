import { cn } from "@/lib/utils";

/** The mark of an archived hub, wherever a hub is listed. DESIGN.md: a badge is Tertiary, its text Label SM. */
export function ArchivedBadge({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full bg-[#3E3FCC] px-2.5 py-0.5 text-[12px] font-semibold text-white",
        className
      )}
    >
      Archived
    </span>
  );
}
