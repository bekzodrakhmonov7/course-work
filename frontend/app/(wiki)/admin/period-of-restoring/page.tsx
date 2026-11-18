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
import { canSeeAdminArea } from "@/lib/permissions";

/**
 * The period of restoring, for system administrators: for how many days a deleted page can be restored,
 * one for the whole wiki. It cannot be switched off, and a change holds for pages deleted after it.
 */
export default function PeriodOfRestoringPage() {
  const { user } = useAuth();
  const allowed = useRequireAccess(canSeeAdminArea(user), "/dashboard");
  // Load nothing while the redirect is pending; a denied caller would only get a 403.
  const periodRes = useResource((api) => api.periodOfRestoring.get(), [], {
    fallback: "Failed to load the period of restoring",
    enabled: allowed,
  });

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
            <PeriodForm restorableDays={periodRes.data.restorable_days} />
          )}
        </div>
      </main>
    </>
  );
}

function PeriodForm({ restorableDays }: { restorableDays: number }) {
  const api = useApiClient();
  const [daysTyped, setDaysTyped] = useState(String(restorableDays));
  // The period the last save set, to say so.
  const [saved, setSaved] = useState<number | null>(null);

  const save = useAsyncAction(
    async () => {
      setSaved(null);
      const days = daysTyped.trim() === "" ? NaN : Number(daysTyped);
      if (!(Number.isInteger(days) && days >= 1 && days <= 365)) {
        throw new Error("Enter a whole number of days from 1 to 365.");
      }
      setSaved((await api.periodOfRestoring.set(days)).restorable_days);
    },
    { fallback: "Failed to save the period of restoring" }
  );

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void save.run();
  }

  return (
    <form onSubmit={onSubmit} noValidate className="max-w-md space-y-4 rounded-lg border border-[#C3C6D7] bg-white p-6">
      <ErrorBanner message={save.error} />
      <Input
        label="Days a deleted page can be restored"
        type="number"
        min={1}
        max={365}
        value={daysTyped}
        onChange={(e) => setDaysTyped(e.target.value)}
        hint="From 1 to 365. A page deleted before a change keeps the date it was given."
      />
      {saved !== null && (
        <p role="status" className="text-sm text-[#0B1C30]">
          {`A page deleted from now on can be restored for ${howMany(saved, "day")}.`}
        </p>
      )}
      <Button type="submit" disabled={save.pending}>
        Save
      </Button>
    </form>
  );
}
