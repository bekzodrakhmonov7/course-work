"use client";

import { AdminScreenFrame } from "@/components/shell";
import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm } from "@/components/whole-number-settings-form";
import { howMany } from "@/lib/deleted-pages";

/**
 * The lockout, for system administrators: how many failed sign-ins in a row, inside how many minutes, close sign-in
 * for an address, for how long, and how many unlock links one lockout allows.
 */
export default function LockoutPage() {
  const lockoutRes = useResource((api) => api.lockout.get(), [], { fallback: "Failed to load the lockout" });

  return (
    <AdminScreenFrame
      segment="lockout"
      intro="When failed sign-ins close sign-in for an address, and for how long. A lockout already started keeps its end."
    >
      <Loaded resource={lockoutRes}>
        {(lockout) => (
          <WholeNumberSettingsForm
            fields={[
              { name: "failed_sign_ins", label: "Failed sign-ins in a row that start a lockout", hint: "From 3 to 20." },
              { name: "window_minutes", label: "Minutes they are counted in" },
              { name: "lockout_minutes", label: "Minutes a lockout lasts" },
              { name: "unlock_links_per_lockout", label: "Unlock links one lockout allows" },
            ]}
            values={lockout}
            save={(api, values) => api.lockout.set(values)}
            savedSentence={(l) =>
              `From now on ${howMany(l.failed_sign_ins, "failed sign-in")} in ${howMany(l.window_minutes, "minute")} ` +
              `close sign-in for ${howMany(l.lockout_minutes, "minute")}, ` +
              `with up to ${howMany(l.unlock_links_per_lockout, "unlock link")}.`
            }
            fallback="Failed to save the lockout"
          />
        )}
      </Loaded>
    </AdminScreenFrame>
  );
}
