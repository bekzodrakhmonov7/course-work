"use client";

import { useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Input } from "@/components/ui/input";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { useApiClient } from "@/components/shell/use-api-client";
import type { ApiClient } from "@/lib/api";

export interface WholeNumberField<K extends string> {
  name: K;
  label: string;
  hint?: string;
}

/**
 * A form for a wiki-wide setting of whole numbers: one input per field, the values in force first. The bounds are the
 * server's: each value is sent as typed, and a refusal shows its sentence.
 */
export function WholeNumberSettingsForm<K extends string>({
  fields,
  values,
  save,
  savedSentence,
  fallback,
}: {
  fields: WholeNumberField<K>[];
  values: Record<K, number>;
  /** Saves the values; resolves with the values in force after. */
  save: (api: ApiClient, values: Record<K, number>) => Promise<Record<K, number>>;
  /** What a save says, of the values in force after it. */
  savedSentence: (values: Record<K, number>) => string;
  fallback: string;
}) {
  const api = useApiClient();
  const [typed, setTyped] = useState(
    () => Object.fromEntries(fields.map((f) => [f.name, String(values[f.name])])) as Record<K, string>
  );
  // The values the last save set, to say so.
  const [saved, setSaved] = useState<Record<K, number> | null>(null);

  const action = useAsyncAction(
    async () => {
      setSaved(null);
      // Sent as typed: an empty or a fractional number is the server's to refuse.
      const sent = Object.fromEntries(
        fields.map((f) => [f.name, typed[f.name].trim() === "" ? NaN : Number(typed[f.name])])
      ) as Record<K, number>;
      setSaved(await save(api, sent));
    },
    { fallback }
  );

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void action.run();
  }

  return (
    <form onSubmit={onSubmit} noValidate className="max-w-md space-y-4 rounded-lg border border-line bg-white p-6">
      <ErrorBanner message={action.error} />
      {fields.map((f) => (
        <Input
          key={f.name}
          label={f.label}
          type="number"
          value={typed[f.name]}
          onChange={(e) => setTyped((t) => ({ ...t, [f.name]: e.target.value }))}
          hint={f.hint}
        />
      ))}
      {saved !== null && (
        <p role="status" className="text-sm text-fg">
          {savedSentence(saved)}
        </p>
      )}
      <Button type="submit" disabled={action.pending}>
        Save
      </Button>
    </form>
  );
}
