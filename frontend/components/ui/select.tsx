"use client";

import { forwardRef, type SelectHTMLAttributes } from "react";
import { cn } from "@/lib/utils";
import { Icon } from "@/components/ui/icon";

export interface SelectOption {
  value: string;
  label: string;
  /** Listed but not choosable, e.g. a role the signed-in user may not assign. */
  disabled?: boolean;
}

interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  options: SelectOption[];
  placeholder?: string;
  error?: string;
  hint?: string;
}

/**
 * Labelled native select. Label, hint and error are wired to the control the
 * same way `Input` does it: an id derived from the label, `htmlFor`, and
 * `aria-describedby` pointing at the hint or the error (the error wins).
 */
export const Select = forwardRef<HTMLSelectElement, SelectProps>(
  (
    {
      className,
      label,
      options,
      placeholder,
      error,
      hint,
      disabled,
      id,
      ...props
    },
    ref
  ) => {
    const selectId = id || label?.toLowerCase().replace(/\s+/g, "-");
    return (
      <div className={cn("w-full", className)}>
        {label && (
          <label
            htmlFor={selectId}
            className="mb-1.5 block text-sm font-medium text-fg"
          >
            {label}
          </label>
        )}
        <div className="relative">
          <select
            ref={ref}
            id={selectId}
            disabled={disabled}
            className={cn(
              "h-8 w-full appearance-none rounded-md border bg-white px-2.5 pr-8 text-sm text-fg outline-none transition-colors",
              error
                ? "border-danger focus:ring-3 focus:ring-danger/15"
                : "border-line-strong hover:border-fg-subtle focus:border-accent focus:ring-3 focus:ring-accent/15",
              disabled && "cursor-not-allowed bg-surface-subtle opacity-60"
            )}
            aria-invalid={error ? "true" : undefined}
            aria-describedby={
              error ? `${selectId}-error` : hint ? `${selectId}-hint` : undefined
            }
            {...props}
          >
            {placeholder && (
              <option value="" disabled>
                {placeholder}
              </option>
            )}
            {options.map((opt) => (
              <option key={opt.value} value={opt.value} disabled={opt.disabled}>
                {opt.label}
              </option>
            ))}
          </select>
          <Icon
            name="expand_more"
            className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-[16px] text-fg-muted"
          />
        </div>
        {error && (
          <p id={`${selectId}-error`} className="mt-1 text-xs text-danger" role="alert">
            {error}
          </p>
        )}
        {hint && !error && (
          <p id={`${selectId}-hint`} className="mt-1 flex items-center gap-1 text-xs text-fg-muted">
            <Icon name="info" className="text-[14px]" />
            {hint}
          </p>
        )}
      </div>
    );
  }
);

Select.displayName = "Select";
