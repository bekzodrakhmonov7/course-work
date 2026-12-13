"use client";

import { useState } from "react";
import { NumberSettingRow, SettingsForm, numberTyped } from "@/components/settings-sections";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { useApiClient } from "@/components/shell/use-api-client";
import type { ApiClient } from "@/lib/api";

export interface WholeNumberField<K extends string> {
  name: K;
  label: string;
  /** What the number counts, after its box: "minutes". */
  unit: string;
  /** Its bounds, where the screen states them: "3 to 20". */
  bounds?: string;
  /** One line under the label, only for a consequence the label does not say. */
  description?: string;
}

/**
 * The rows and footer of a wiki-wide setting of whole numbers: one row per field, the values in force first. The
 * bounds are the server's: each value is sent as typed, and a refusal shows its sentence.
 */
export function WholeNumberSettingsForm<K extends string>({
  fields,
  values,
  save,
  sentence,
  fallback,
}: {
  fields: WholeNumberField<K>[];
  values: Record<K, number>;
  /** Saves the values; resolves with the values in force after. */
  save: (api: ApiClient, values: Record<K, number>) => Promise<Record<K, number>>;
  /** What holds with the values given, in plain words: those in force, or those typed. */
  sentence: (values: Record<K, number>) => string;
  fallback: string;
}) {
  const api = useApiClient();
  const asTyped = (of: Record<K, number>) =>
    Object.fromEntries(fields.map((f) => [f.name, String(of[f.name])])) as Record<K, string>;
  const [inForce, setInForce] = useState(values);
  const [typed, setTyped] = useState(() => asTyped(values));
  const [saved, setSaved] = useState(false);

  const numbers = Object.fromEntries(fields.map((f) => [f.name, numberTyped(typed[f.name])])) as Record<K, number>;

  const action = useAsyncAction(
    async () => {
      const now = await save(api, numbers);
      setInForce(now);
      setTyped(asTyped(now));
      setSaved(true);
    },
    { fallback }
  );

  return (
    <SettingsForm
      action={action}
      unsaved={fields.some((f) => typed[f.name].trim() !== String(inForce[f.name]))}
      saved={saved}
      sentence={fields.every((f) => Number.isFinite(numbers[f.name])) ? sentence(numbers) : null}
      onDiscard={() => {
        setTyped(asTyped(inForce));
        setSaved(false);
      }}
    >
      {fields.map((f) => (
        <NumberSettingRow
          key={f.name}
          label={f.label}
          description={f.description}
          unit={f.unit}
          bounds={f.bounds}
          value={typed[f.name]}
          onChange={(value) => setTyped((t) => ({ ...t, [f.name]: value }))}
        />
      ))}
    </SettingsForm>
  );
}
