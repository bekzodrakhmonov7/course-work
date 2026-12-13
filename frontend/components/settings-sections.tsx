"use client";

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import type { AsyncAction } from "@/components/ui/use-async-action";

/** One section of a page of wiki-wide settings: its anchor, its heading, what it is for, and its card. */
export interface SettingsSection {
  id: string;
  title: string;
  intro: string;
  content: ReactNode;
}

/**
 * The sections of a page of wiki-wide settings: a row of links to each first, then each with its heading and what it is
 * for beside its card. Each section loads and saves on its own, so one that fails to load hides none of the others.
 */
export function SettingsSections({ sections }: { sections: SettingsSection[] }) {
  const sectionsRef = useRef<HTMLDivElement>(null);

  // An address naming a section, such as the old address of a setting, is opened before the sections are there for
  // the browser to scroll to, and they grow as each loads. The section named is scrolled to whenever they change
  // size, until the person scrolls, types, clicks or resizes the window themselves.
  useEffect(() => {
    const named = document.getElementById(window.location.hash.slice(1));
    if (!named || !sectionsRef.current) return;
    const keepInView = new ResizeObserver(() => named.scrollIntoView());
    keepInView.observe(sectionsRef.current);
    const ACTS = ["wheel", "touchstart", "keydown", "pointerdown", "resize"];
    function stop() {
      keepInView.disconnect();
      for (const act of ACTS) window.removeEventListener(act, stop);
    }
    for (const act of ACTS) window.addEventListener(act, stop);
    return stop;
  }, []);

  return (
    <>
      <nav aria-label="Sections" className="mb-8 flex flex-wrap gap-2">
        {sections.map((s) => (
          <a
            key={s.id}
            href={`#${s.id}`}
            className="inline-flex h-7 items-center rounded-md border border-line bg-white px-2.5 text-sm text-fg-muted transition-colors hover:bg-surface-muted hover:text-fg"
          >
            {s.title}
          </a>
        ))}
      </nav>
      <div ref={sectionsRef}>
        {sections.map((s) => (
          <section
            key={s.id}
            id={s.id}
            aria-labelledby={`${s.id}-title`}
            className="grid scroll-mt-6 gap-4 border-t border-line py-8 lg:grid-cols-3 lg:gap-8"
          >
            <div>
              <h2 id={`${s.id}-title`} className="text-lg font-semibold text-fg">
                {s.title}
              </h2>
              <p className="mt-1 text-sm text-fg-muted">{s.intro}</p>
            </div>
            <div className="space-y-4 lg:col-span-2">{s.content}</div>
          </section>
        ))}
      </div>
    </>
  );
}

/**
 * The card of a section's settings: a refusal above its fields, which sit two to a row where the card is wide enough,
 * and a footer with what the last save said beside the Save button. A field that needs the whole row spans both
 * columns (`@xl:col-span-2`). Save is a primary button only while its card has a change not saved, so that a screen of
 * many cards keeps to one accent and the card being changed stands out.
 */
export function SettingsForm({
  action,
  said,
  children,
}: {
  action: AsyncAction<[]>;
  /** What the last save said, as its `role="status"` sentences. */
  said?: ReactNode;
  children: ReactNode;
}) {
  const [changed, setChanged] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (await action.run()) setChanged(false);
  }

  return (
    <form
      onSubmit={onSubmit}
      onChange={() => setChanged(true)}
      noValidate
      className="@container rounded-lg border border-line bg-white"
    >
      <div className="space-y-4 p-6">
        <ErrorBanner message={action.error} />
        <div className="grid gap-x-6 gap-y-4 @xl:grid-cols-2">{children}</div>
      </div>
      <div className="flex items-center gap-4 rounded-b-lg border-t border-line bg-surface-subtle px-6 py-3">
        <div className="min-w-0 flex-1 space-y-1">{said}</div>
        <Button type="submit" variant={changed ? "primary" : "secondary"} disabled={action.pending}>
          Save
        </Button>
      </div>
    </form>
  );
}
