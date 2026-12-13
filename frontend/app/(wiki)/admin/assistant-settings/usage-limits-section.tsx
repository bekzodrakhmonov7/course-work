"use client";

import { AdminScreenFrame } from "@/components/shell";
import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm, type WholeNumberField } from "@/components/whole-number-settings-form";
import type { UsageLimits } from "@/lib/api";

const FIELDS: WholeNumberField<keyof UsageLimits>[] = [
  {
    name: "questions_per_minute",
    label: "Questions a person may ask a minute",
    hint: "Across hubs. The next question past it is refused until the minute is over.",
  },
  {
    name: "user_daily_tokens",
    label: "Tokens a person may use a day",
    hint: "In and out, from 00:00 UTC. Questions already running may pass it.",
  },
  {
    name: "hub_daily_tokens",
    label: "Tokens a hub may use a day",
    hint: "In and out, from 00:00 UTC, by everyone asking in the hub.",
  },
];

/**
 * How much the assistant may be used, for system administrators: one set of limits for the whole wiki, holding from
 * the next question. The bounds are the server's: a value outside them is refused with its sentence.
 */
export default function UsageLimitsPage() {
  const limitsRes = useResource((api) => api.usageLimits.get(), [], {
    fallback: "Failed to load the usage limits",
  });

  return (
    <AdminScreenFrame
      segment="usage-limits"
      intro="How many questions a person may ask a minute, and how many tokens a person and a hub may use a day."
    >
      <Loaded resource={limitsRes}>
        {(limits) => (
          <WholeNumberSettingsForm
            values={limits}
            fields={FIELDS}
            save={(api, values) => api.usageLimits.set(values)}
            savedSentence={() => "Saved. It holds from the next question."}
            fallback="Failed to save the usage limits"
          />
        )}
      </Loaded>
    </AdminScreenFrame>
  );
}
