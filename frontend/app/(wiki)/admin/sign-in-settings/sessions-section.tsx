"use client";

import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm, type WholeNumberField } from "@/components/whole-number-settings-form";
import { howMany } from "@/lib/deleted-pages";
import type { SessionTimes } from "@/lib/api";

const FIELDS: WholeNumberField<keyof SessionTimes>[] = [
  {
    name: "idle_minutes",
    label: "Minutes a session lasts unused",
    hint: "A browser without a request for this long is signed out.",
  },
  {
    name: "lifetime_hours",
    label: "Hours a session lasts at most",
    hint: "Counted from sign-in, however the session is used. 7 days at most.",
  },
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
    <Loaded resource={timesRes}>
      {(times) => (
        <WholeNumberSettingsForm
          fields={FIELDS}
          values={times}
          save={(api, values) => api.sessionTimes.set(values)}
          savedSentence={(t) =>
            `Every session, those open included, now ends after ${howMany(t.idle_minutes, "minute")} unused or ` +
            `${howMany(t.lifetime_hours, "hour")} after sign-in.`
          }
          fallback="Failed to save the session times"
        />
      )}
    </Loaded>
  );
}
