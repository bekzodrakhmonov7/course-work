"use client";

import { LoadedSettings } from "@/components/settings-sections";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm } from "@/components/whole-number-settings-form";
import { howMany } from "@/lib/deleted-pages";

/**
 * The lockout, for system administrators: how many failed sign-ins in a row, inside how many minutes, close sign-in
 * for an address, for how long, and how many unlock links one lockout allows.
 */
export function LockoutSection() {
  const lockoutRes = useResource((api) => api.lockout.get(), [], { fallback: "Failed to load the lockout" });

  return (
    <LoadedSettings resource={lockoutRes}>
      {(lockout) => (
        <WholeNumberSettingsForm
          fields={[
            {
              name: "failed_sign_ins",
              label: "Failed sign-ins in a row that start a lockout",
              unit: "sign-ins",
              bounds: "3 to 20",
            },
            { name: "window_minutes", label: "Counted within", unit: "minutes" },
            { name: "lockout_minutes", label: "A lockout lasts", unit: "minutes" },
            { name: "unlock_links_per_lockout", label: "Unlock links per lockout", unit: "links" },
          ]}
          values={lockout}
          save={(api, values) => api.lockout.set(values)}
          sentence={(l) =>
            `${howMany(l.failed_sign_ins, "failed sign-in")} in ${howMany(l.window_minutes, "minute")} ` +
            `close sign-in for ${howMany(l.lockout_minutes, "minute")}, ` +
            `with up to ${howMany(l.unlock_links_per_lockout, "unlock link")}.`
          }
          fallback="Failed to save the lockout"
        />
      )}
    </LoadedSettings>
  );
}
