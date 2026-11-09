import type { ReactNode } from "react";
import { Icon } from "@/components/ui/icon";

export function ErrorBanner({ message, action }: { message: string; action?: ReactNode }) {
  if (!message) return null;
  return (
    <div className="rounded-lg bg-red-50 border border-red-200 p-2.5 text-sm text-[#BA1A1A] flex items-start gap-2">
      <Icon name="error" className="text-[18px] shrink-0 mt-0.5" />
      <span className="flex-1">{message}</span>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}
