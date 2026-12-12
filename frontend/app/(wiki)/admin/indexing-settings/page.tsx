"use client";

import { useState, type FormEvent } from "react";
import { AdminScreenFrame } from "@/components/shell";
import { useApiClient } from "@/components/shell/use-api-client";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Input } from "@/components/ui/input";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import type { IndexingSettings } from "@/lib/api";

type Field = keyof IndexingSettings;

const FIELDS: { name: Field; label: string; hint: string }[] = [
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
      <Loaded resource={settingsRes}>{(settings) => <SettingsForm settings={settings} />}</Loaded>
    </AdminScreenFrame>
  );
}

function SettingsForm({ settings }: { settings: IndexingSettings }) {
  const api = useApiClient();
  const [typed, setTyped] = useState<Record<Field, string>>(
    () => Object.fromEntries(FIELDS.map(({ name }) => [name, String(settings[name])])) as Record<Field, string>
  );
  // The settings the last save set, to say so.
  const [saved, setSaved] = useState<IndexingSettings | null>(null);

  const save = useAsyncAction(
    async () => {
      setSaved(null);
      // Sent as typed: an empty or a fractional number is the server's to refuse.
      const sent = Object.fromEntries(
        FIELDS.map(({ name }) => [name, Number(typed[name].trim() === "" ? NaN : typed[name])])
      ) as IndexingSettings;
      setSaved(await api.indexingSettings.set(sent));
    },
    { fallback: "Failed to save the indexing settings" }
  );

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void save.run();
  }

  return (
    <form onSubmit={onSubmit} noValidate className="max-w-md space-y-4 rounded-lg border border-line bg-white p-6">
      <ErrorBanner message={save.error} />
      {FIELDS.map(({ name, label, hint }) => (
        <Input
          key={name}
          label={label}
          type="number"
          min={0}
          value={typed[name]}
          onChange={(e) => setTyped((now) => ({ ...now, [name]: e.target.value }))}
          hint={hint}
        />
      ))}
      {saved !== null && (
        <p role="status" className="text-sm text-fg">
          Saved. A version indexed from now on is cut into passages of {saved.passage_size_tokens} tokens, overlapping
          by {saved.passage_overlap_tokens}.
        </p>
      )}
      <Button type="submit" disabled={save.pending}>
        Save
      </Button>
    </form>
  );
}
