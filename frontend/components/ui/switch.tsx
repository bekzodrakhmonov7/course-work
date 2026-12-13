import { cn } from "@/lib/utils";

/** Something that is on or off. It names itself: `label` is its accessible name, said nowhere on the screen. */
export function Switch({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      onClick={() => onChange(!checked)}
      className={cn(
        "flex h-5 w-9 shrink-0 items-center rounded-full p-0.5 transition-colors",
        "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent",
        checked ? "justify-end bg-accent" : "justify-start bg-fg-subtle"
      )}
    >
      <span className="size-4 rounded-full bg-surface" />
    </button>
  );
}
