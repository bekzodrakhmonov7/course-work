import { Icon } from "@/components/ui/icon";

export function ErrorBanner({ message }: { message: string }) {
  if (!message) return null;
  return (
    <div className="rounded-lg bg-red-50 border border-red-200 p-2.5 text-sm text-[#BA1A1A] flex items-start gap-2">
      <Icon name="error" className="text-[18px] shrink-0 mt-0.5" />
      <span>{message}</span>
    </div>
  );
}
