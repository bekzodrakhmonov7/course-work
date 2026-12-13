"use client";

import { AdminScreenFrame } from "@/components/shell";
import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm, type WholeNumberField } from "@/components/whole-number-settings-form";
import type { IndexingSettings } from "@/lib/api";

const FIELDS: WholeNumberField<keyof IndexingSettings>[] = [
  {
    name: "delay_notice_minutes",
    label: "Minutes before a delayed version is noticed",
    hint: "Counted from its save; the indexing overview then gives every system administrator a notice.",
  },
  {
    name: "most_waiting_versions",
    label: "Versions a hub may have waiting",
    hint: "With that many waiting to be indexed, an edit that would add more to the hub is refused.",
  },
  {
    name: "passage_size_tokens",
    label: "Tokens of a passage",
    hint: "For versions indexed after a change; passages already made stay, and nothing is rebuilt.",
  },
  {
    name: "passage_overlap_tokens",
    label: "Tokens of the overlap",
    hint: "How much of a passage the next one begins with; smaller than a passage.",
  },
];

/**
 * The indexing settings, for system administrators: when a delayed version is noticed, how many versions of a hub may
 * wait to be indexed, and the size and overlap of passages, for the whole wiki. The bounds are the server's: a value
 * outside them is refused with its sentence.
 */
export default function IndexingSettingsPage() {
  const settingsRes = useResource((api) => api.indexingSettings.get(), [], {
    fallback: "Failed to load the indexing settings",
  });

  return (
    <AdminScreenFrame
      segment="indexing-settings"
      intro="How indexing is tuned to the server, and the size of the passages text is cut into."
    >
      <Loaded resource={settingsRes}>
        {(settings) => (
          <WholeNumberSettingsForm
            fields={FIELDS}
            values={settings}
            save={(api, values) => api.indexingSettings.set(values)}
            savedSentence={(s) =>
              `Saved. A version indexed from now on is cut into passages of ${s.passage_size_tokens} tokens, ` +
              `overlapping by ${s.passage_overlap_tokens}.`
            }
            fallback="Failed to save the indexing settings"
          />
        )}
      </Loaded>
    </AdminScreenFrame>
  );
}
