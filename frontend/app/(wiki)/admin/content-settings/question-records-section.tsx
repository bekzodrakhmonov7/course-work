"use client";

import { useState } from "react";
import { SettingsForm } from "@/components/settings-sections";
import { useApiClient } from "@/components/shell/use-api-client";
import { Input } from "@/components/ui/input";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import { howMany } from "@/lib/deleted-pages";

/**
 * The period of question records, for system administrators: for how many days the wiki keeps the record of a
 * question, one for the whole wiki. A change holds for records made after it. The bounds are the server's: a value
 * outside them is refused with its sentence.
 */
export function QuestionRecordsSection() {
  const periodRes = useResource((api) => api.questionRecordsPeriod.get(), [], {
    fallback: "Failed to load the period of question records",
  });

  return <Loaded resource={periodRes}>{(period) => <PeriodForm days={period.kept_days} />}</Loaded>;
}

function PeriodForm({ days }: { days: number }) {
  const api = useApiClient();
  const [typed, setTyped] = useState(String(days));
  // The period the last save set, to say so.
  const [saved, setSaved] = useState<number | null>(null);

  const save = useAsyncAction(
    async () => {
      setSaved(null);
      // Sent as typed: an empty or a fractional number is the server's to refuse.
      setSaved((await api.questionRecordsPeriod.set(Number(typed.trim() === "" ? NaN : typed))).kept_days);
    },
    { fallback: "Failed to save the period of question records" }
  );

  return (
    <SettingsForm
      action={save}
      said={
        saved !== null && (
          <p role="status" className="text-sm text-fg">
            The record of a question asked from now on is kept for {howMany(saved, "day")}.
          </p>
        )
      }
    >
      <Input
        label="Days a question record is kept"
        type="number"
        min={1}
        value={typed}
        onChange={(e) => setTyped(e.target.value)}
        hint="A record made before a change keeps the time it was given."
      />
    </SettingsForm>
  );
}
