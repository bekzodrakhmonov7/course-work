"use client";

import { useId } from "react";

/**
 * A choice of one among two or three, all of them in view: radio buttons drawn as the segments of one control. They
 * are the browser's own, so the arrow keys move the choice and Tab enters the group at the one chosen.
 */
export function Segmented<T extends string>({
  label,
  options,
  value,
  onChange,
}: {
  /** The group's accessible name. */
  label: string;
  options: readonly { value: T; label: string }[];
  value: T;
  onChange: (value: T) => void;
}) {
  const name = useId();
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex gap-0.5 rounded-lg bg-surface-muted p-0.5">
      {options.map((option) => (
        <label
          key={option.value}
          className="relative flex h-7 cursor-pointer items-center rounded-md border border-transparent px-3 text-sm font-medium text-fg-muted transition-colors hover:text-fg has-checked:border-line-strong has-checked:bg-surface has-checked:text-fg has-focus-visible:outline-2 has-focus-visible:outline-offset-1 has-focus-visible:outline-accent"
        >
          <input
            type="radio"
            name={name}
            value={option.value}
            checked={option.value === value}
            onChange={() => onChange(option.value)}
            className="sr-only"
          />
          {option.label}
        </label>
      ))}
    </div>
  );
}
