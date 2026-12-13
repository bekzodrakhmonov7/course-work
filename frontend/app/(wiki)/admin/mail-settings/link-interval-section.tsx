"use client";

import { AdminScreenFrame } from "@/components/shell";
import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm } from "@/components/whole-number-settings-form";
import { howMany } from "@/lib/deleted-pages";

/**
 * The link interval, for system administrators: the shortest time between two reset links, or two unlock links,
 * emailed to one user, so that nobody can fill a mailbox or void each link before it is opened.
 */
export default function LinkIntervalPage() {
  const intervalRes = useResource((api) => api.linkInterval.get(), [], {
    fallback: "Failed to load the link interval",
  });

  return (
    <AdminScreenFrame
      segment="link-interval"
      intro="How long the wiki waits before it emails a user another reset link or another unlock link."
    >
      <Loaded resource={intervalRes}>
        {(interval) => (
          <WholeNumberSettingsForm
            fields={[{ name: "minutes", label: "Minutes between two emailed links", hint: "From 1 to 60." }]}
            values={interval}
            save={(api, values) => api.linkInterval.set(values)}
            savedSentence={(i) =>
              `From now on a user is emailed at most one reset link and one unlock link in ${howMany(i.minutes, "minute")}.`
            }
            fallback="Failed to save the link interval"
          />
        )}
      </Loaded>
    </AdminScreenFrame>
  );
}
