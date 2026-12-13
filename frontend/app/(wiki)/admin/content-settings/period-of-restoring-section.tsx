"use client";

import { useState } from "react";
import { SettingsForm } from "@/components/settings-sections";
import { useApiClient } from "@/components/shell/use-api-client";
import { Input } from "@/components/ui/input";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import { howMany } from "@/lib/deleted-pages";

const DAYS_AT_MOST = 365;

/**
 * The period of restoring, for system administrators: for how many days a deleted page can be restored,
 * one for the whole wiki. It cannot be switched off, and a change holds for pages deleted after it.
 */
export function PeriodOfRestoringSection() {
  const periodRes = useResource((api) => api.periodOfRestoring.get(), [], {
    fallback: "Failed to load the period of restoring",
  });

  return <Loaded resource={periodRes}>{(period) => <PeriodForm days={period.restorable_days} />}</Loaded>;
}

function PeriodForm({ days }: { days: number }) {
  const api = useApiClient();
  const [daysTyped, setDaysTyped] = useState(String(days));
  // The period the last save set, to say so.
  const [saved, setSaved] = useState<number | null>(null);

  const save = useAsyncAction(
    async () => {
      setSaved(null);
      const days = daysTyped.trim() === "" ? NaN : Number(daysTyped);
      if (!(Number.isInteger(days) && days >= 1 && days <= DAYS_AT_MOST)) {
        throw new Error(`Enter a whole number of days from 1 to ${DAYS_AT_MOST}.`);
      }
      setSaved((await api.periodOfRestoring.set(days)).restorable_days);
    },
    { fallback: "Failed to save the period of restoring" }
  );

  return (
    <SettingsForm
      action={save}
      said={
        saved !== null && (
          <p role="status" className="text-sm text-fg">
            A page deleted from now on can be restored for {howMany(saved, "day")}.
          </p>
        )
      }
    >
      <Input
        label="Days a deleted page can be restored"
        type="number"
        min={1}
        max={DAYS_AT_MOST}
        value={daysTyped}
        onChange={(e) => setDaysTyped(e.target.value)}
        hint={`From 1 to ${DAYS_AT_MOST}. A page deleted before a change keeps the date it was given.`}
      />
    </SettingsForm>
  );
}
