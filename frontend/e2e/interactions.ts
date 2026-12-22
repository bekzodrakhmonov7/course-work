/**
 * The count of interactions of NFR-05 ("asking, opening a reference, editing and uploading take at most three
 * interactions each"), over the steps the walkthrough (interactions.e2e.ts) performed and recorded.
 *
 * Two readings, both counted:
 *   - by the rule: one click, one key press that acts, or one entry (a text typed, a file chosen) with its submit
 *     is one interaction;
 *   - every act: the entry and its submit are counted apart.
 */

/** A click; an entry (text typed or a file chosen in the system's dialog); the click or key that submits the entry before it; a key press that acts. */
export type StepKind = "click" | "entry" | "submit" | "key";

export interface Step {
  kind: StepKind;
  what: string;
  /** Only where the member starts on the list of hubs: the click that opens the hub. */
  toTheHub?: boolean;
  screenshot?: string;
}

export interface Count {
  /** From the hub's page. */
  byRule: number;
  everyAct: number;
  /** From the list of hubs, where signing in lands: the click on the hub counted too. */
  byRuleFromHubs: number;
  everyActFromHubs: number;
}

export function countInteractions(steps: Step[]): Count {
  const inHub = steps.filter((s) => !s.toTheHub);
  // A submit is one with its entry only when it comes right after it.
  const merged = inHub.filter((s, i) => s.kind === "submit" && inHub[i - 1]?.kind === "entry").length;
  const toTheHub = steps.length - inHub.length;
  return {
    byRule: inHub.length - merged,
    everyAct: inHub.length,
    byRuleFromHubs: inHub.length - merged + toTheHub,
    everyActFromHubs: inHub.length + toTheHub,
  };
}

export const MOST = 3;
