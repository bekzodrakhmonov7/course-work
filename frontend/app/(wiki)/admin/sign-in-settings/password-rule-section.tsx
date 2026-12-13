"use client";

import { AdminScreenFrame } from "@/components/shell";
import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm } from "@/components/whole-number-settings-form";

/**
 * The password rule's lengths, for system administrators: the shortest and the longest password that may be set. A
 * change applies when a password is set from now on; a password set before keeps signing in.
 */
export default function PasswordRulePage() {
  const ruleRes = useResource((api) => api.passwordRule.get(), [], { fallback: "Failed to load the password rule" });

  return (
    <AdminScreenFrame
      segment="password-rule"
      intro="How long a password may be. The rest of the rule stays: no unsafe password, no word of one's name or address."
    >
      <Loaded resource={ruleRes}>
        {(rule) => (
          <WholeNumberSettingsForm
            fields={[
              { name: "shortest", label: "Shortest password, in characters", hint: "From 8 to 64." },
              { name: "longest", label: "Longest password, in characters", hint: "From 64 to 1024." },
            ]}
            values={rule}
            save={(api, values) => api.passwordRule.set(values)}
            savedSentence={(r) =>
              `A password set from now on is ${r.shortest} to ${r.longest} characters long. One set before still signs in.`
            }
            fallback="Failed to save the password rule"
          />
        )}
      </Loaded>
    </AdminScreenFrame>
  );
}
