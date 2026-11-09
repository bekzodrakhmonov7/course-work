import { Spinner } from "@/components/ui/spinner";

export function WikiSkeleton() {
  return (
    <div className="flex min-h-dvh items-center justify-center bg-[#F8F9FF]">
      <Spinner className="h-8 w-8" />
    </div>
  );
}
