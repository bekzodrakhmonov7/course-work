"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Input } from "@/components/ui/input";
import { Loaded } from "@/components/ui/loaded";
import type { AsyncAction } from "@/components/ui/use-async-action";
import type { Resource } from "@/components/ui/use-resource";
import { cn } from "@/lib/utils";

/** One section of a page of wiki-wide settings: its anchor, its heading and its card. */
export interface SettingsSection {
  id: string;
  title: string;
  /** One short line under the heading, only for a consequence the settings themselves do not say. */
  intro?: string;
  /** The card's rows and footer. */
  content: ReactNode;
}

/** How a card tells its page that it holds a change not saved. Outside a page of settings nobody listens. */
const UnsavedContext = createContext<(unsaved: boolean) => void>(() => {});

/** What a person does that moves the page themselves: from then on it follows them, not an address or a link. */
const ACTS = ["wheel", "touchstart", "keydown", "pointerdown", "resize"];

/**
 * The sections of a page of wiki-wide settings: a rail of links to each, which marks the one being read and those
 * with a change not saved and says how many there are, beside one card per section. The rail stays in view while the
 * cards scroll where the page is wide enough for both, and stands above them where it is not. Each section loads and
 * saves on its own, so one that fails to load hides none of the others.
 */
export function SettingsSections({ sections }: { sections: SettingsSection[] }) {
  const sectionsRef = useRef<HTMLDivElement>(null);
  const [unsaved, setUnsaved] = useState<ReadonlySet<string>>(() => new Set());
  const report = useCallback((id: string, has: boolean) => {
    setUnsaved((before) => {
      if (before.has(id) === has) return before;
      const after = new Set(before);
      if (has) after.add(id);
      else after.delete(id);
      return after;
    });
  }, []);

  const ids = sections.map((s) => s.id).join(" ");
  const [reading, setReading] = useState(sections[0]?.id);
  // A section the address or a link of the rail named stays the one marked until the person moves the page.
  const named = useRef(false);

  // An address naming a section, such as the old address of a setting, is opened before the sections are there for
  // the browser to scroll to, and they grow as each loads. The section named is scrolled to whenever they change
  // size, until the person scrolls, types, clicks or resizes the window themselves.
  useEffect(() => {
    const target = document.getElementById(window.location.hash.slice(1));
    if (!target || !sectionsRef.current) return;
    const keepInView = new ResizeObserver(() => target.scrollIntoView());
    keepInView.observe(sectionsRef.current);
    function stop() {
      keepInView.disconnect();
      for (const act of ACTS) window.removeEventListener(act, stop);
    }
    for (const act of ACTS) window.addEventListener(act, stop);
    return stop;
  }, []);

  // The section being read is the last one that has passed a line across what scrolls. The line goes down the screen
  // as the page is scrolled, from its top to its bottom, so the first section is marked at the start and the last one
  // at the end, however little the page scrolls.
  useEffect(() => {
    const scroller = sectionsRef.current?.closest("main");
    if (!scroller) return;
    const all = ids.split(" ");
    const inAddress = window.location.hash.slice(1);
    if (all.includes(inAddress)) {
      setReading(inAddress);
      named.current = true;
    }
    function mark() {
      if (named.current) return;
      const most = scroller!.scrollHeight - scroller!.clientHeight;
      const line =
        scroller!.getBoundingClientRect().top + (most > 0 ? scroller!.scrollTop / most : 0) * scroller!.clientHeight;
      const passed = all.filter((id) => (document.getElementById(id)?.getBoundingClientRect().top ?? Infinity) <= line);
      setReading(passed.at(-1) ?? all[0]);
    }
    const follow = () => {
      named.current = false;
    };
    scroller.addEventListener("scroll", mark, { passive: true });
    for (const act of ACTS) window.addEventListener(act, follow, { passive: true });
    return () => {
      scroller.removeEventListener("scroll", mark);
      for (const act of ACTS) window.removeEventListener(act, follow);
    };
  }, [ids]);

  return (
    <div className="@container">
      <div className="flex flex-col gap-6 @3xl:flex-row @3xl:items-start @3xl:gap-10">
        <nav aria-label="On this page" className="flex flex-col gap-0.5 @3xl:sticky @3xl:top-6 @3xl:w-46 @3xl:shrink-0">
          <p className="px-2.5 pb-1.5 text-xs text-fg-muted">On this page</p>
          {sections.map((s) => (
            <a
              key={s.id}
              href={`#${s.id}`}
              aria-current={reading === s.id ? "location" : undefined}
              onClick={() => {
                named.current = true;
                setReading(s.id);
              }}
              className={cn(
                "relative flex h-7.5 items-center justify-between gap-2 rounded-md px-2.5 text-sm transition-colors",
                reading === s.id ? "bg-surface-muted font-medium text-fg" : "text-fg-muted hover:bg-surface-muted hover:text-fg"
              )}
            >
              {s.title}
              {unsaved.has(s.id) && (
                <>
                  <span className="sr-only">, unsaved changes</span>
                  <span aria-hidden className="size-1.5 shrink-0 rounded-full bg-accent" />
                </>
              )}
            </a>
          ))}
          <p role="status" className="mx-2.5 mt-3 text-xs text-fg-muted">
            {unsaved.size === 0
              ? "Everything on this page is saved."
              : `Unsaved changes in ${unsaved.size} ${unsaved.size === 1 ? "section" : "sections"}.`}
          </p>
        </nav>
        <div ref={sectionsRef} className="flex min-w-0 flex-1 flex-col gap-5">
          {sections.map((s) => (
            <SectionCard key={s.id} section={s} report={report} />
          ))}
        </div>
      </div>
    </div>
  );
}

function SectionCard({ section, report }: { section: SettingsSection; report: (id: string, has: boolean) => void }) {
  const { id, title, intro, content } = section;
  const reportOwn = useCallback((has: boolean) => report(id, has), [report, id]);
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="scroll-mt-6 rounded-lg border border-line bg-surface">
      <div className="px-5 py-4">
        <h2 id={`${id}-title`} className="text-lg font-semibold text-fg">
          {title}
        </h2>
        {intro && <p className="mt-0.5 text-sm text-fg-muted">{intro}</p>}
      </div>
      <UnsavedContext.Provider value={reportOwn}>{content}</UnsavedContext.Provider>
    </section>
  );
}

/** A section's settings once they are read: its rows and footer. Until then a spinner, or why they were not read. */
export function LoadedSettings<T>({ resource, children }: { resource: Resource<T>; children: (data: T) => ReactNode }) {
  if (resource.status === "ready") return <>{children(resource.data)}</>;
  return (
    <div className="border-t border-line px-5 py-4">
      <Loaded resource={resource} compact>
        {children}
      </Loaded>
    </div>
  );
}

/**
 * What a card holds under its heading: one row per setting, a refusal of the last save, and a footer that says in
 * plain words what the values mean. While nothing is changed the footer says what is in effect; with a change it
 * says what will be after saving, beside Discard and Save; after a save it says that it is saved. So a page of many
 * cards shows one accent only, on the card being changed.
 */
export function SettingsForm({
  action,
  unsaved,
  saved,
  sentence,
  onDiscard,
  children,
}: {
  /** The save. */
  action: AsyncAction<[]>;
  /** Whether what is typed differs from what is in force. */
  unsaved: boolean;
  /** Whether the last save went through, with nothing discarded since. */
  saved: boolean;
  /** What holds with the values typed, in plain words; null while they cannot be worded, a number being no number. */
  sentence: string | null;
  /** Puts back the values in force. */
  onDiscard: () => void;
  children: ReactNode;
}) {
  const report = useContext(UnsavedContext);
  useEffect(() => {
    report(unsaved);
    return () => report(false);
  }, [report, unsaved]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (unsaved) await action.run();
  }

  const lead = unsaved ? (sentence === null ? "Unsaved changes." : "After saving:") : saved ? "Saved." : "In effect:";
  return (
    <form onSubmit={onSubmit} noValidate>
      {children}
      {action.error && (
        <div role="alert" className="border-t border-line px-5 py-3">
          <ErrorBanner message={action.error} />
        </div>
      )}
      <div
        className={cn(
          "flex min-h-12 flex-wrap items-center gap-x-4 gap-y-2 rounded-b-lg border-t border-line px-5 py-2",
          unsaved ? "bg-accent-subtle" : "bg-surface-subtle"
        )}
      >
        <p role="status" className="min-w-0 flex-[1_1_320px] text-sm text-fg-muted">
          <span className={cn("font-medium", unsaved ? "text-accent" : saved ? "text-success" : "text-fg")}>{lead}</span>{" "}
          {sentence}
        </p>
        {unsaved && (
          <div className="flex gap-2">
            <Button
              type="button"
              variant="secondary"
              disabled={action.pending}
              onClick={() => {
                action.reset();
                onDiscard();
              }}
            >
              Discard
            </Button>
            <Button type="submit" disabled={action.pending}>
              Save
            </Button>
          </div>
        )}
      </div>
    </form>
  );
}

/** How much room a row gives its control: a number with its unit and bounds, a field of text, or what it takes. */
const CONTROL = {
  number: "flex-[0_0_232px]",
  text: "flex-[0_1_340px]",
  own: "",
};

/**
 * One setting of a card: its label, with at most one line under it, and its control at the right. `htmlFor` names
 * the one field the label is for; a control of several parts names itself.
 */
export function SettingRow({
  label,
  htmlFor,
  description,
  descriptionId,
  control = "number",
  children,
}: {
  label: string;
  htmlFor?: string;
  description?: ReactNode;
  descriptionId?: string;
  control?: keyof typeof CONTROL;
  children: ReactNode;
}) {
  return (
    <div className="flex flex-wrap items-center gap-x-6 gap-y-2 border-t border-line px-5 py-3 text-sm">
      <div className="min-w-0 flex-[1_1_280px]">
        {htmlFor ? (
          <label htmlFor={htmlFor} className="block font-medium text-fg">
            {label}
          </label>
        ) : (
          <p className="font-medium text-fg">{label}</p>
        )}
        {description && (
          <div id={descriptionId} className="text-fg-muted">
            {description}
          </div>
        )}
      </div>
      <div className={cn("flex min-w-0 items-center gap-2", CONTROL[control])}>{children}</div>
    </div>
  );
}

/**
 * A setting that is one whole number: a narrow box, what the number counts after it, and its bounds where the screen
 * states them. The number is kept as typed, and its bounds are the server's to hold it to.
 */
export function NumberSettingRow({
  label,
  description,
  unit,
  bounds,
  control = "number",
  value,
  onChange,
}: {
  label: string;
  description?: string;
  /** What the number counts, after its box: "minutes". */
  unit: string;
  /** Its bounds, where the screen states them: "3 to 20". */
  bounds?: string;
  /** "text" in a card of fields of text, so that its box starts where theirs do. */
  control?: "number" | "text";
  value: string;
  onChange: (typed: string) => void;
}) {
  const id = useId();
  const about = [`${id}-unit`, bounds && `${id}-bounds`, description && `${id}-about`].filter(Boolean).join(" ");
  return (
    <SettingRow label={label} htmlFor={id} description={description} descriptionId={`${id}-about`} control={control}>
      {/* As wide as four digits, and wider with a longer number, so that none of it is cut off. */}
      <div className="min-w-18 shrink-0" style={{ width: `calc(${value.length}ch + 1.5rem)` }}>
        <Input
          id={id}
          inputMode="numeric"
          autoComplete="off"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          aria-describedby={about}
          className="text-right tabular-nums"
        />
      </div>
      <span id={`${id}-unit`} className="text-fg-muted">
        {unit}
      </span>
      {bounds && (
        <span id={`${id}-bounds`} className="ml-auto text-xs text-fg-muted">
          {bounds}
        </span>
      )}
    </SettingRow>
  );
}

/** The whole number typed, as it is sent: an empty box is no number, and a fraction is the server's to refuse. */
export const numberTyped = (typed: string): number => (typed.trim() === "" ? NaN : Number(typed));
