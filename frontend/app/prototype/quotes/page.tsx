"use client";

// PROTOTYPE, throwaway — not part of the wiki. Question: how should a chat answer show the verbatim Quotes of the
// documentation, so that a newcomer who never clicks a source still sees what the documentation says?
// Five variants on one route, switched with `?variant=V0..V4` (bar at the bottom, or ← →). Mock data only, no backend.
// Also: `?q=` one exchange (sev2, credit, budget, leave), `?quotes=closed` (V1 folded), `?failed=remove`.

import { Suspense } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Icon } from "@/components/ui/icon";
import { PrototypeSwitcher } from "@/components/prototype-switcher";
import { EXCHANGES } from "./mock-data";
import { VARIANTS } from "./variants";

function Toggle({
  label,
  param,
  options,
}: {
  label: string;
  param: string;
  options: { value: string; label: string }[];
}) {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const current = params.get(param) ?? options[0].value;
  return (
    <div className="flex items-center gap-1">
      <span className="text-fuchsia-900/70">{label}:</span>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          onClick={() => {
            const next = new URLSearchParams(params.toString());
            next.set(param, o.value);
            router.replace(`${pathname}?${next}`, { scroll: false });
          }}
          className={`rounded-full px-2 py-0.5 ${
            current === o.value ? "bg-fuchsia-700 text-white" : "bg-white text-fuchsia-900 hover:bg-fuchsia-100"
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

function Prototype() {
  const params = useSearchParams();
  const variant = VARIANTS.find((v) => v.key === params.get("variant")) ?? VARIANTS[0];
  const q = params.get("q") ?? "all";
  const quotesOpen = params.get("quotes") !== "closed";
  const failed = params.get("failed") === "remove" ? "remove" : "mark";
  const exchanges = q === "all" ? EXCHANGES : EXCHANGES.filter((e) => e.key === q);
  const { Component } = variant;

  return (
    <div className="flex h-dvh flex-col bg-surface-subtle">
      {/* Prototype chrome: not part of the design being judged. */}
      <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 border-b-2 border-dashed border-fuchsia-400 bg-fuchsia-50 px-6 py-2 text-xs">
        <span className="font-semibold text-fuchsia-900">PROTOTYPE · Quotes</span>
        <Toggle
          label="Question"
          param="q"
          options={[{ value: "all", label: "All" }, ...EXCHANGES.map((e) => ({ value: e.key, label: e.label }))]}
        />
        {variant.key === "V1" && (
          <Toggle
            label="Quotes"
            param="quotes"
            options={[
              { value: "open", label: "Always visible" },
              { value: "closed", label: "Collapsed" },
            ]}
          />
        )}
        {["V1", "V2", "V3"].includes(variant.key) && (
          <Toggle
            label="Unsupported sentence"
            param="failed"
            options={[
              { value: "mark", label: "Marked" },
              { value: "remove", label: "Removed" },
            ]}
          />
        )}
      </div>

      <div className="flex-1 overflow-y-auto px-6 py-6 pb-24">
        <div className="mx-auto max-w-3xl space-y-6">
          {exchanges.map((ex) => (
            <div key={ex.key} id={ex.key} className="space-y-4">
              <div className="flex justify-end gap-4">
                <div className="max-w-[80%] rounded-lg bg-accent px-5 py-3 text-sm leading-relaxed text-white">
                  {ex.question}
                </div>
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-surface-muted">
                  <span className="text-xs font-semibold text-accent">N</span>
                </div>
              </div>
              <div className="flex gap-4">
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-accent">
                  <Icon name="auto_awesome" className="text-[16px] text-white" />
                </div>
                <div className="w-full max-w-[80%]">
                  <div className="rounded-lg border border-line bg-white px-5 py-3 text-sm leading-relaxed text-fg">
                    {/* Remount on any switch so V1's per-Quote folding starts from the toggle's state. */}
                    <Component
                      key={`${variant.key}-${quotesOpen}-${failed}`}
                      exchange={ex}
                      quotesOpen={quotesOpen}
                      failed={failed}
                    />
                  </div>
                  <p className="mt-2 text-xs text-fg-muted">{ex.modelLabel}</p>
                </div>
              </div>
            </div>
          ))}
        </div>
      </div>
      <PrototypeSwitcher variants={VARIANTS} />
    </div>
  );
}

export default function Page() {
  return (
    <Suspense>
      <Prototype />
    </Suspense>
  );
}
