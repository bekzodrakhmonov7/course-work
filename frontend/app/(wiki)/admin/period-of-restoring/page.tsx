"use client";

import { useState, type FormEvent } from "react";
import { useAuth } from "@/components/auth-provider";
import { useRequireAccess, WikiTopbar } from "@/components/shell";
import { useApiClient } from "@/components/shell/use-api-client";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { useResource } from "@/components/ui/use-resource";
import { howMany } from "@/lib/deleted-pages";
import type { ApiClient } from "@/lib/api";
import { canSeeAdminArea } from "@/lib/permissions";

/**
 * The period of restoring, for system administrators: for how many days a deleted page can be restored,
 * one for the whole wiki. It cannot be switched off, and a change holds for pages deleted after it.
 * Beside it, the same for how many days a question record is kept.
 */
export default function PeriodOfRestoringPage() {
  const { user } = useAuth();
  const allowed = useRequireAccess(canSeeAdminArea(user), "/dashboard");
  // Load nothing while the redirect is pending; a denied caller would only get a 403.
  const periodRes = useResource(
    (api) => Promise.all([api.periodOfRestoring.get(), api.questionRecordsPeriod.get()]),
    [],
    { fallback: "Failed to load the period of restoring", enabled: allowed }
  );
  if (!allowed) return null;

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: "Admin", href: "/admin/users" },
          { label: "Period of restoring" },
        ]}
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-6xl">
          <div className="mb-6">
            <h1 className="text-2xl font-semibold text-[#0B1C30]">Period of restoring</h1>
            <p className="mt-1 text-[13px] text-[#737686]">
              For how many days a deleted page can be restored before it is gone for good.
            </p>
          </div>

          {periodRes.status === "loading" ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : periodRes.status === "error" ? (
            <ErrorBanner message={periodRes.error.message} />
          ) : (
            <>
              <DaysForm
                days={periodRes.data[0].restorable_days}
                most={365}
                label="Days a deleted page can be restored"
                hint="From 1 to 365. A page deleted before a change keeps the date it was given."
                saveLabel="Save"
                fallback="Failed to save the period of restoring"
                save={async (api, days) => (await api.periodOfRestoring.set(days)).restorable_days}
                said={(days) => `A page deleted from now on can be restored for ${howMany(days, "day")}.`}
              />
              <div className="mb-4 mt-8">
                <h2 className="text-lg font-semibold text-[#0B1C30]">Question records</h2>
                <p className="mt-1 text-[13px] text-[#737686]">
                  For how many days the wiki keeps its record of a question asked in a chat, whatever the asker does
                  with their chat.
                </p>
              </div>
              <DaysForm
                days={periodRes.data[1].kept_days}
                most={3650}
                label="Days a question record is kept"
                hint="From 1 to 3650. A record made before a change keeps the time it was given."
                saveLabel="Save the period of question records"
                fallback="Failed to save the period of question records"
                save={async (api, days) => (await api.questionRecordsPeriod.set(days)).kept_days}
                said={(days) => `The record of a question asked from now on is kept for ${howMany(days, "day")}.`}
              />
            </>
          )}
        </div>
      </main>
    </>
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
    <form onSubmit={onSubmit} noValidate className="max-w-md space-y-4 rounded-lg border border-[#C3C6D7] bg-white p-6">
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
        <p role="status" className="text-sm text-[#0B1C30]">
          {props.said(saved)}
        </p>
      )}
      <Button type="submit" disabled={save.pending} aria-label={props.saveLabel}>
        Save
      </Button>
    </form>
  );
}
