"use client";

// PROTOTYPE, throwaway. A floating bar cycling a prototype's variants through `?variant=`; ← and → do the same.

import { useEffect } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Icon } from "@/components/ui/icon";

export function PrototypeSwitcher({ variants }: { variants: readonly { key: string; name: string }[] }) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const current = Math.max(
    0,
    variants.findIndex((v) => v.key === params.get("variant")),
  );

  const go = (step: number) => {
    const next = new URLSearchParams(params.toString());
    next.set("variant", variants[(current + step + variants.length) % variants.length].key);
    router.replace(`${pathname}?${next}`, { scroll: false });
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return;
      if (e.key === "ArrowLeft") go(-1);
      if (e.key === "ArrowRight") go(1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  if (process.env.NODE_ENV === "production") return null;
  const v = variants[current];
  return (
    <div className="fixed bottom-5 left-1/2 z-50 -translate-x-1/2 flex items-center gap-1 rounded-full bg-zinc-900 px-2 py-1.5 text-white shadow-2xl ring-2 ring-fuchsia-500">
      <button type="button" aria-label="Previous variant" onClick={() => go(-1)} className="rounded-full p-1 hover:bg-white/15">
        <Icon name="chevron_left" className="text-[20px]" />
      </button>
      <span className="min-w-[180px] text-center text-sm font-medium">
        {v.key} <span className="text-white/70">({v.name})</span>
        <span className="ml-2 text-[11px] text-white/40">
          {current + 1}/{variants.length}
        </span>
      </span>
      <button type="button" aria-label="Next variant" onClick={() => go(1)} className="rounded-full p-1 hover:bg-white/15">
        <Icon name="chevron_right" className="text-[20px]" />
      </button>
    </div>
  );
}
