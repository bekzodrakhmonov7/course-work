import { cn } from "@/lib/utils";

export function Table({
  children,
  className,
  "aria-label": label,
}: {
  children: React.ReactNode;
  className?: string;
  "aria-label"?: string;
}) {
  return (
    <div className={cn("w-full overflow-hidden rounded-lg border border-[#C3C6D7]", className)}>
      <table aria-label={label} className="w-full border-collapse text-[13px]">
        {children}
      </table>
    </div>
  );
}

export function Thead({ children }: { children: React.ReactNode }) {
  return (
    <thead className="bg-[#F2F3FF] text-[12px] font-bold uppercase tracking-wider text-[#737686]">
      {children}
    </thead>
  );
}

export function Tbody({ children }: { children: React.ReactNode }) {
  return <tbody className="bg-white">{children}</tbody>;
}

export function Tr({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <tr className={cn("border-b border-[#C3C6D7] transition-colors last:border-b-0 hover:bg-[#DCE9FF]", className)}>
      {children}
    </tr>
  );
}

export function Th({
  children,
  className,
}: {
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <th className={cn("px-4 py-2.5 text-left font-bold", className)}>
      {children}
    </th>
  );
}

export function Td({
  children,
  className,
  ...props
}: React.TdHTMLAttributes<HTMLTableCellElement>) {
  return (
    <td
      className={cn("px-4 py-3 align-middle text-[#0B1C30]", className)}
      {...props}
    >
      {children}
    </td>
  );
}
