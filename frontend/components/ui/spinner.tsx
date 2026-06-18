import { cn } from "@/lib/utils";

export function Spinner({ className }: { className?: string }) {
  return (
    <div
      className={cn("animate-spin h-5 w-5 border-2 border-primary border-t-transparent rounded-full", className)}
      role="status"
      aria-label="Loading"
    />
  );
}
