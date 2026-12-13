"use client";

import { LoadedSettings } from "@/components/settings-sections";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm, type WholeNumberField } from "@/components/whole-number-settings-form";
import { howMany } from "@/lib/deleted-pages";
import type { UsageLimits } from "@/lib/api";

const FIELDS: WholeNumberField<keyof UsageLimits>[] = [
  {
    name: "questions_per_minute",
    label: "Questions a person may ask",
    description: "Counted across hubs.",
    unit: "a minute",
  },
  {
    name: "user_daily_tokens",
    label: "Tokens a person may use",
    description: "Questions already running may pass it.",
    unit: "a day",
  },
  { name: "hub_daily_tokens", label: "Tokens a hub may use", unit: "a day" },
];

/**
 * How much the assistant may be used, for system administrators: one set of limits for the whole wiki, holding from
 * the next question. The bounds are the server's: a value outside them is refused with its sentence.
 */
export function UsageLimitsSection() {
  const limitsRes = useResource((api) => api.usageLimits.get(), [], {
    fallback: "Failed to load the usage limits",
  });

  return (
    <LoadedSettings resource={limitsRes}>
      {(limits) => (
        <WholeNumberSettingsForm
          values={limits}
          fields={FIELDS}
          save={(api, values) => api.usageLimits.set(values)}
          sentence={(l) =>
            `A person may ask ${howMany(l.questions_per_minute, "question")} a minute and use ` +
            `${l.user_daily_tokens} tokens a day; a hub may use ${l.hub_daily_tokens} tokens a day.`
          }
          fallback="Failed to save the usage limits"
        />
      )}
    </LoadedSettings>
  );
}
