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
    <header className="flex h-12 shrink-0 items-center justify-between border-b border-[#C3C6D7] bg-white px-4">
      <nav className="flex items-center gap-2 text-[13px] text-[#737686]">
        {breadcrumbs.map((crumb, i) => (
          <span key={i} className="flex items-center gap-2">
            {i > 0 && <Icon name="chevron_right" className="text-sm text-[#737686]" />}
            {crumb.href ? (
              <Link
                href={crumb.href}
                className="hover:text-[#2563EB] transition-colors"
              >
                {crumb.label}
              </Link>
            ) : (
              <span className="text-[#0B1C30] font-medium truncate max-w-[200px]">
                {crumb.label}
              </span>
            )}
          </span>
        ))}
      </nav>
      <div className="flex items-center gap-2">
        {actions && <div className="flex items-center gap-1">{actions}</div>}
      </div>
    </header>
  );
}
