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
            className="mb-1.5 block text-sm font-medium text-foreground"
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
              "w-full appearance-none rounded-lg border bg-white px-3 py-2 pr-10 text-[13px] text-[#0B1C30] outline-none transition-all",
              error
                ? "border-[#BA1A1A] focus:border-[#BA1A1A] focus:ring-2 focus:ring-[#BA1A1A]/20"
                : "border-[#C3C6D7] focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/20",
              disabled && "cursor-not-allowed bg-[#F2F3FF] opacity-60"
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
            className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-[18px] text-[#737686]"
          />
        </div>
        {error && (
          <p id={`${selectId}-error`} className="mt-1 text-xs text-[#BA1A1A]" role="alert">
            {error}
          </p>
        )}
        {hint && !error && (
          <p id={`${selectId}-hint`} className="mt-1 flex items-center gap-1 text-xs text-[#737686]">
            <Icon name="info" className="text-[14px]" />
            {hint}
          </p>
        )}
      </div>
    );
  }
);

Select.displayName = "Select";
