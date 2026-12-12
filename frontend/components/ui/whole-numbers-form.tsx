"use client";

import { useState, type FormEvent } from "react";
import { useApiClient } from "@/components/shell/use-api-client";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Input } from "@/components/ui/input";
import { useAsyncAction } from "@/components/ui/use-async-action";
import type { ApiClient } from "@/lib/api/client";

export interface WholeNumberField<K extends string> {
  name: K;
  label: string;
  hint?: string;
}

/**
 * A form of wiki-wide settings that are whole numbers, saved together. The bounds are the server's: each value is
 * sent as typed, and a refusal shows the server's sentence.
 */
export function WholeNumbersForm<K extends string>({
  values,
  fields,
  save,
  fallback,
}: {
  values: Record<K, number>;
  fields: WholeNumberField<K>[];
  save: (api: ApiClient, values: Record<K, number>) => Promise<unknown>;
  fallback: string;
}) {
  const api = useApiClient();
  const [typed, setTyped] = useState(
    () => Object.fromEntries(fields.map((f) => [f.name, String(values[f.name])])) as Record<K, string>
  );
  const [saved, setSaved] = useState(false);

  const saving = useAsyncAction(
    async () => {
      setSaved(false);
      // Sent as typed: an empty or a fractional number is the server's to refuse.
      const sent = Object.fromEntries(
        fields.map((f) => [f.name, typed[f.name].trim() === "" ? NaN : Number(typed[f.name])])
      ) as Record<K, number>;
      await save(api, sent);
      setSaved(true);
    },
    { fallback }
  );

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void saving.run();
  }

  return (
    <form onSubmit={onSubmit} noValidate className="max-w-md space-y-4 rounded-lg border border-line bg-white p-6">
      <ErrorBanner message={saving.error} />
      {fields.map((f) => (
        <Input
          key={f.name}
          label={f.label}
          type="number"
          value={typed[f.name]}
          onChange={(e) => setTyped((now) => ({ ...now, [f.name]: e.target.value }))}
          hint={f.hint}
        />
      ))}
      {saved && (
        <p role="status" className="text-sm text-fg">
          Saved. It holds from the next question.
        </p>
      )}
      <Button type="submit" disabled={saving.pending}>
        Save
      </Button>
    </form>
  );
}
