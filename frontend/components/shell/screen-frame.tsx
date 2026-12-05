import type { ReactNode } from "react";
import { cn } from "@/lib/utils";
import { ADMIN_HOME, adminScreen, hubScreen, type AdminSegment, type HubSegment } from "@/lib/screens";
import { useActiveHub } from "./hub-provider";
import { WikiTopbar } from "./topbar";

interface ScreenFrameProps {
  /** Said under the heading. */
  intro?: ReactNode;
  /** Beside the heading, such as a button acting on the whole screen. */
  headerAction?: ReactNode;
  /** In the top bar, after the breadcrumb. */
  topbarActions?: ReactNode;
  children: ReactNode;
}

/** A screen of the administration: its breadcrumb and heading are its title in `ADMIN_SCREENS`. */
export function AdminScreenFrame({ segment, ...props }: ScreenFrameProps & { segment: AdminSegment }) {
  const { title } = adminScreen(segment);
  return (
    <Frame
      breadcrumbs={[{ label: "Administration", href: ADMIN_HOME }, { label: title }]}
      title={title}
      column="max-w-6xl"
      header="mb-6"
      {...props}
    />
  );
}

/**
 * A screen of the active hub: its breadcrumb is the hub and its title in `HUB_SCREENS`, under its heading. `wide`
 * for a screen of many columns.
 */
export function HubScreenFrame({
  segment,
  wide = false,
  ...props
}: ScreenFrameProps & { segment: HubSegment; wide?: boolean }) {
  const { hub } = useActiveHub();
  const { title } = hubScreen(segment)!;
  return (
    <Frame
      breadcrumbs={[{ label: hub.name, href: `/hubs/${hub.id}` }, { label: title }]}
      title={title}
      column={cn(wide ? "max-w-6xl" : "max-w-5xl", "space-y-4")}
      gap="gap-3"
      {...props}
    />
  );
}

function Frame({
  breadcrumbs,
  title,
  column,
  header,
  gap = "gap-4",
  intro,
  headerAction,
  topbarActions,
  children,
}: ScreenFrameProps & {
  breadcrumbs: { label: string; href?: string }[];
  title: string;
  column: string;
  header?: string;
  /** Between the heading and `headerAction` when they wrap. */
  gap?: string;
}) {
  const heading = (
    <div className={cn(!headerAction && header)}>
      <h1 className="text-xl font-semibold text-fg">{title}</h1>
      {intro && <p className="mt-1 text-sm text-fg-muted">{intro}</p>}
    </div>
  );
  return (
    <>
      <WikiTopbar breadcrumbs={breadcrumbs} actions={topbarActions} />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className={cn("mx-auto", column)}>
          {headerAction ? (
            <div className={cn(header, "flex flex-wrap items-start justify-between", gap)}>
              {heading}
              {headerAction}
            </div>
          ) : (
            heading
          )}
          {children}
        </div>
      </main>
    </>
  );
}
