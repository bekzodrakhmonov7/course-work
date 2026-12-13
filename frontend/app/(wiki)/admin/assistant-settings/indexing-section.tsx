"use client";

import { LoadedSettings } from "@/components/settings-sections";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm, type WholeNumberField } from "@/components/whole-number-settings-form";
import { howMany } from "@/lib/deleted-pages";
import type { IndexingSettings } from "@/lib/api";

const FIELDS: WholeNumberField<keyof IndexingSettings>[] = [
  {
    name: "delay_notice_minutes",
    label: "A delayed version is noticed after",
    description: "Counted from its save; every system administrator then gets a notice.",
    unit: "minutes",
  },
  {
    name: "most_waiting_versions",
    label: "Versions a hub may have waiting",
    description: "At that many, an edit that would add more is refused.",
    unit: "versions",
  },
  { name: "passage_size_tokens", label: "Passage size", unit: "tokens" },
  {
    name: "passage_overlap_tokens",
    label: "Passage overlap",
    description: "What the next passage begins with; smaller than a passage.",
    unit: "tokens",
  },
];

/**
 * The indexing settings, for system administrators: when a delayed version is noticed, how many versions of a hub may
 * wait to be indexed, and the size and overlap of passages, for the whole wiki. The bounds are the server's: a value
 * outside them is refused with its sentence.
 */
export function IndexingSection() {
  const settingsRes = useResource((api) => api.indexingSettings.get(), [], {
    fallback: "Failed to load the indexing settings",
  });

  return (
    <LoadedSettings resource={settingsRes}>
      {(settings) => (
        <WholeNumberSettingsForm
          fields={FIELDS}
          values={settings}
          save={(api, values) => api.indexingSettings.set(values)}
          sentence={(s) =>
            `A version delayed for ${howMany(s.delay_notice_minutes, "minute")} is noticed, and a hub may have ` +
            `${howMany(s.most_waiting_versions, "version")} waiting. A version indexed from now on is cut into ` +
            `passages of ${s.passage_size_tokens} tokens, overlapping by ${s.passage_overlap_tokens}.`
          }
          fallback="Failed to save the indexing settings"
        />
      )}
    </LoadedSettings>
  );
}
