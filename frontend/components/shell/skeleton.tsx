import { Spinner } from "@/components/ui/spinner";

export function WikiSkeleton() {
  return (
    <div className="flex min-h-dvh items-center justify-center bg-surface">
      <Spinner className="h-8 w-8" />
    </div>
  );
}
