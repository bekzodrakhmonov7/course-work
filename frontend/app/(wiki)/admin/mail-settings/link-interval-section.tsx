"use client";

import { LoadedSettings } from "@/components/settings-sections";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm } from "@/components/whole-number-settings-form";
import { howMany } from "@/lib/deleted-pages";

/**
 * The link interval, for system administrators: the shortest time between two reset links, or two unlock links,
 * emailed to one user, so that nobody can fill a mailbox or void each link before it is opened.
 */
export function LinkIntervalSection() {
  const intervalRes = useResource((api) => api.linkInterval.get(), [], {
    fallback: "Failed to load the link interval",
  });

  return (
    <LoadedSettings resource={intervalRes}>
      {(interval) => (
        <WholeNumberSettingsForm
          fields={[{ name: "minutes", label: "Wait between two emailed links", unit: "minutes", bounds: "1 to 60" }]}
          values={interval}
          save={(api, values) => api.linkInterval.set(values)}
          sentence={(i) =>
            `A user is emailed another reset or unlock link after ${howMany(i.minutes, "minute")} at the earliest.`
          }
          fallback="Failed to save the link interval"
        />
      )}
    </LoadedSettings>
  );
}
