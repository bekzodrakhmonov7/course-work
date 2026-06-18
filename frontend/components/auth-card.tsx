import type { ReactNode } from "react";
import Image from "next/image";

interface AuthCardProps {
  children: ReactNode;
  title: string;
  subtitle: string;
}

export function AuthCard({ children, title, subtitle }: AuthCardProps) {
  return (
    <div className="flex min-h-dvh items-center justify-center bg-surface px-4 py-12">
      <div className="w-full max-w-md rounded-xl border border-border bg-surface-card p-8 shadow-sm">
        <div className="mb-8 text-center">
          <div className="mx-auto mb-6 flex h-12 w-12 items-center justify-center rounded-xl bg-primary/10">
            <Image
              src="/logo.svg"
              alt="Course Work"
              width={24}
              height={24}
              className="object-contain"
            />
          </div>
          <h1 className="text-2xl font-bold text-foreground">{title}</h1>
          <p className="mt-1 text-sm text-secondary">{subtitle}</p>
        </div>
        {children}
      </div>
    </div>
  );
}