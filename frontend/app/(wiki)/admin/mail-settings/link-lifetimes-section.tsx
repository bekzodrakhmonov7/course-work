"use client";

import { LoadedSettings } from "@/components/settings-sections";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm, type WholeNumberField } from "@/components/whole-number-settings-form";
import { howMany } from "@/lib/deleted-pages";
import type { LinkLifetimes } from "@/lib/api";

const FIELDS: WholeNumberField<keyof LinkLifetimes>[] = [
  { name: "invitation_hours", label: "An invitation link works for", unit: "hours", bounds: "1 to 720" },
  { name: "reset_link_hours", label: "A password reset link works for", unit: "hours", bounds: "1 to 24" },
];

/**
 * How long an emailed link works, for system administrators: an invitation link and a password reset link, one
 * lifetime each for the whole wiki. A change holds for links sent after it; a link sent before keeps its expiry. The
 * bounds are the server's: a value outside them is refused with its sentence.
 */
export function LinkLifetimesSection() {
  const lifetimesRes = useResource((api) => api.linkLifetimes.get(), [], {
    fallback: "Failed to load the link lifetimes",
  });

  return (
    <LoadedSettings resource={lifetimesRes}>
      {(lifetimes) => (
        <WholeNumberSettingsForm
          fields={FIELDS}
          values={lifetimes}
          save={(api, values) => api.linkLifetimes.set(values)}
          sentence={(l) =>
            `An invitation link works for ${howMany(l.invitation_hours, "hour")}, ` +
            `a password reset link for ${howMany(l.reset_link_hours, "hour")}.`
          }
          fallback="Failed to save the link lifetimes"
        />
      )}
    </LoadedSettings>
  );
}
