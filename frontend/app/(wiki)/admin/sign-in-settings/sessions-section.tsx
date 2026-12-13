"use client";

import { LoadedSettings } from "@/components/settings-sections";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm, type WholeNumberField } from "@/components/whole-number-settings-form";
import { howMany } from "@/lib/deleted-pages";
import type { SessionTimes } from "@/lib/api";

const FIELDS: WholeNumberField<keyof SessionTimes>[] = [
  { name: "idle_minutes", label: "Signed out when unused for", unit: "minutes" },
  { name: "lifetime_hours", label: "Signed out at the latest after", unit: "hours", bounds: "7 days at most" },
];

/**
 * How long a session lasts, for system administrators: the minutes it lasts unused and the hours it lasts at most, for
 * the whole wiki. A change holds for every session at its next request, those open included. The bounds are the
 * server's: a value outside them is refused with its sentence.
 */
export function SessionsSection() {
  const timesRes = useResource((api) => api.sessionTimes.get(), [], {
    fallback: "Failed to load the session times",
  });

  return (
    <LoadedSettings resource={timesRes}>
      {(times) => (
        <WholeNumberSettingsForm
          fields={FIELDS}
          values={times}
          save={(api, values) => api.sessionTimes.set(values)}
          sentence={(t) =>
            `Every session ends after ${howMany(t.idle_minutes, "minute")} unused or ` +
            `${howMany(t.lifetime_hours, "hour")} after sign-in.`
          }
          fallback="Failed to save the session times"
        />
      )}
    </LoadedSettings>
  );
}
