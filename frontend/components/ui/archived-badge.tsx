import { cn } from "@/lib/utils";

/** The mark of an archived hub, wherever a hub is listed: a quiet grey tag, never a solid fill. */
export function ArchivedBadge({ className }: { className?: string }) {
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-sm bg-surface-muted px-1.5 py-0.5 text-xs font-medium text-fg-muted",
        className
      )}
    >
      Archived
    </span>
  );
}
