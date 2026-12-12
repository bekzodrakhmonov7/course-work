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
import { howMany } from "@/lib/deleted-pages";
import type { ApiClient } from "@/lib/api";

/**
 * The period of restoring, for system administrators: for how many days a deleted page can be restored,
 * one for the whole wiki. It cannot be switched off, and a change holds for pages deleted after it.
 */
export default function PeriodOfRestoringPage() {
  const periodRes = useResource((api) => api.periodOfRestoring.get(), [], {
    fallback: "Failed to load the period of restoring",
  });

  return (
    <AdminScreenFrame
      segment="period-of-restoring"
      intro="For how many days a deleted page can be restored before it is gone for good."
    >
      <Loaded resource={periodRes}>
        {(period) => (
          <DaysForm
            days={period.restorable_days}
            most={365}
            label="Days a deleted page can be restored"
            hint="From 1 to 365. A page deleted before a change keeps the date it was given."
            saveLabel="Save"
            fallback="Failed to save the period of restoring"
            save={async (api, days) => (await api.periodOfRestoring.set(days)).restorable_days}
            said={(days) => `A page deleted from now on can be restored for ${howMany(days, "day")}.`}
          />
        )}
      </Loaded>
    </AdminScreenFrame>
  );
}

/** A period of 1 to `most` whole days, saved with `save`; `said` tells what the saved period means. */
function DaysForm(props: {
  days: number;
  most: number;
  label: string;
  hint: string;
  saveLabel: string;
  fallback: string;
  save: (api: ApiClient, days: number) => Promise<number>;
  said: (days: number) => string;
}) {
  const api = useApiClient();
  const [daysTyped, setDaysTyped] = useState(String(props.days));
  // The period the last save set, to say so.
  const [saved, setSaved] = useState<number | null>(null);

  const save = useAsyncAction(
    async () => {
      setSaved(null);
      const days = daysTyped.trim() === "" ? NaN : Number(daysTyped);
      if (!(Number.isInteger(days) && days >= 1 && days <= props.most)) {
        throw new Error(`Enter a whole number of days from 1 to ${props.most}.`);
      }
      setSaved(await props.save(api, days));
    },
    { fallback: props.fallback }
  );

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void save.run();
  }

  return (
    <form onSubmit={onSubmit} noValidate className="max-w-md space-y-4 rounded-lg border border-line bg-white p-6">
      <ErrorBanner message={save.error} />
      <Input
        label={props.label}
        type="number"
        min={1}
        max={props.most}
        value={daysTyped}
        onChange={(e) => setDaysTyped(e.target.value)}
        hint={props.hint}
      />
      {saved !== null && (
        <p role="status" className="text-sm text-fg">
          {props.said(saved)}
        </p>
      )}
      <Button type="submit" disabled={save.pending} aria-label={props.saveLabel}>
        Save
      </Button>
    </form>
  );
}
