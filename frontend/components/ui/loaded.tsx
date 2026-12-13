import type { ReactNode } from "react";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Spinner } from "@/components/ui/spinner";
import type { Resource } from "@/components/ui/use-resource";

/**
 * One remote read rendered: a spinner while it loads, its error in a banner, else `children` given its data.
 * `compact` is the small spinner of a section inside a page, without the page's padding.
 */
export function Loaded<T>({
  resource,
  compact = false,
  children,
}: {
  resource: Resource<T>;
  compact?: boolean;
  children: (data: T) => ReactNode;
}) {
  if (resource.status === "loading") {
    return compact ? (
      <Spinner />
    ) : (
      <div className="flex justify-center py-12">
        <Spinner className="h-8 w-8" />
      </div>
    );
  }
  if (resource.status === "error") return <ErrorBanner message={resource.error.message} />;
  return <>{children(resource.data)}</>;
}
