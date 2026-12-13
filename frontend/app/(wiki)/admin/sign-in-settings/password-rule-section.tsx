"use client";

import { LoadedSettings } from "@/components/settings-sections";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm } from "@/components/whole-number-settings-form";

/**
 * The password rule's lengths, for system administrators: the shortest and the longest password that may be set. A
 * change applies when a password is set from now on; a password set before keeps signing in.
 */
export function PasswordRuleSection() {
  const ruleRes = useResource((api) => api.passwordRule.get(), [], { fallback: "Failed to load the password rule" });

  return (
    <LoadedSettings resource={ruleRes}>
      {(rule) => (
        <WholeNumberSettingsForm
          fields={[
            { name: "shortest", label: "Shortest password", unit: "characters", bounds: "8 to 64" },
            { name: "longest", label: "Longest password", unit: "characters", bounds: "64 to 1024" },
          ]}
          values={rule}
          save={(api, values) => api.passwordRule.set(values)}
          sentence={(r) =>
            `A password set from now on is ${r.shortest} to ${r.longest} characters long. One set before still signs in.`
          }
          fallback="Failed to save the password rule"
        />
      )}
    </LoadedSettings>
  );
}
