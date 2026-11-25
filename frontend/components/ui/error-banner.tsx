import type { ReactNode } from "react";
import { Icon } from "@/components/ui/icon";

export function ErrorBanner({ message, action }: { message: string; action?: ReactNode }) {
  if (!message) return null;
  return (
    <div className="flex items-start gap-2.5 rounded-md border border-danger/20 bg-danger-subtle px-3 py-2.5 text-sm text-danger">
      <Icon name="error" className="mt-0.5 shrink-0 text-[16px]" />
      <span className="flex-1">{message}</span>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}
