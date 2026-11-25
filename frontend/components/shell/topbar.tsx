import Link from "next/link";
import { Icon } from "@/components/ui/icon";

export function WikiTopbar({
  breadcrumbs,
  actions,
}: {
  breadcrumbs: { label: string; href?: string }[];
  actions?: React.ReactNode;
}) {
  return (
    <header className="flex h-12 shrink-0 items-center justify-between gap-4 border-b border-line bg-white px-5">
      <nav className="flex min-w-0 items-center gap-1.5 text-sm text-fg-muted">
        {breadcrumbs.map((crumb, i) => (
          <span key={i} className="flex min-w-0 items-center gap-1.5">
            {i > 0 && <Icon name="chevron_right" className="text-[16px] text-fg-subtle" />}
            {crumb.href ? (
              <Link href={crumb.href} className="truncate transition-colors hover:text-fg">
                {crumb.label}
              </Link>
            ) : (
              <span className="max-w-[240px] truncate font-medium text-fg">{crumb.label}</span>
            )}
          </span>
        ))}
      </nav>
      {actions && <div className="flex shrink-0 items-center gap-1.5">{actions}</div>}
    </header>
  );
}
