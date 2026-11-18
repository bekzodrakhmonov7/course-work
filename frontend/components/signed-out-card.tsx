import type { ReactNode } from "react";
import Image from "next/image";

/** The centred card of the pages reached without a session: the logo, a title and the page's own content. */
export function SignedOutCard({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle?: string;
  children: ReactNode;
}) {
  return (
    <div className="min-h-screen flex items-center justify-center bg-[#F1F5F9] p-4">
      <main className="w-full max-w-[480px] bg-white rounded-xl border border-[#E2E8F0] shadow-[0_4px_6px_-1px_rgba(0,0,0,0.1),0_2px_4px_-1px_rgba(0,0,0,0.06)] p-6 md:p-8 flex flex-col items-center">
        <header className="text-center mb-6">
          <div className="w-16 h-16 bg-[#2563EB] rounded-full flex items-center justify-center mb-4 mx-auto overflow-hidden">
            <Image
              src="/logo.svg"
              alt="Course Work"
              width={40}
              height={40}
              className="object-contain brightness-0 invert"
            />
          </div>
          <h1 className="text-2xl font-semibold text-[#0F172A] mb-1">{title}</h1>
          {subtitle && <p className="text-sm text-[#6B7280]">{subtitle}</p>}
        </header>
        {children}
      </main>
    </div>
  );
}
