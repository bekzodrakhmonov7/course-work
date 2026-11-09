"use client";

import { Icon } from "@/components/ui/icon";

/** Show/hide control for a password field; pass it as `Input`'s `trailing`. */
export function PasswordToggle({ shown, onToggle }: { shown: boolean; onToggle: () => void }) {
  return (
    <button
      type="button"
      onClick={onToggle}
      className="text-[#737686] hover:text-[#2563EB] transition-colors duration-200"
      aria-label={shown ? "Hide password" : "Show password"}
    >
      <Icon name={shown ? "visibility_off" : "visibility"} className="text-[20px]" />
    </button>
  );
}
