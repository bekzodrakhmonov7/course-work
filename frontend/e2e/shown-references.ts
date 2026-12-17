/**
 * What the display test (display.e2e.ts) reads from an answer's screen: every link of the page outside the wiki's
 * frame (its sidebar `aside` and its top bar `header`), as the browser gives them. The chat screen has no `main`
 * element (only the screens built on ScreenFrame do), so the links are not looked for inside one.
 */
export type ShownLink = { href: string; chip: boolean; number: boolean; frame: boolean };

/** The references shown (the chips under an answer, an icon inside, and the passage numbers in its text), as paths,
 * and every link to another origin, outside the frame. */
export function shownReferences(links: ShownLink[], own: string): { references: string[]; outside_links: string[] } {
  const shown = links.filter((l) => !l.frame);
  return {
    references: shown.filter((l) => l.chip || l.number).map((l) => new URL(l.href).pathname),
    outside_links: shown.filter((l) => new URL(l.href).origin !== own).map((l) => l.href),
  };
}
