"use client";

import { LoadedSettings } from "@/components/settings-sections";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm } from "@/components/whole-number-settings-form";
import { howMany } from "@/lib/deleted-pages";

/**
 * The period of restoring, for system administrators: for how many days a deleted page can be restored,
 * one for the whole wiki. It cannot be switched off, and a change holds for pages deleted after it. The bounds are the
 * server's: a value outside them is refused with its sentence.
 */
export function PeriodOfRestoringSection() {
  const periodRes = useResource((api) => api.periodOfRestoring.get(), [], {
    fallback: "Failed to load the period of restoring",
  });

  return (
    <LoadedSettings resource={periodRes}>
      {(period) => (
        <WholeNumberSettingsForm
          fields={[
            { name: "restorable_days", label: "A deleted page can be restored for", unit: "days", bounds: "1 to 365" },
          ]}
          values={period}
          save={(api, values) => api.periodOfRestoring.set(values.restorable_days)}
          sentence={(p) => `A page deleted from now on can be restored for ${howMany(p.restorable_days, "day")}.`}
          fallback="Failed to save the period of restoring"
        />
      )}
    </LoadedSettings>
  );
}
