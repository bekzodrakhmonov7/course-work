"use client";

import { LoadedSettings } from "@/components/settings-sections";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm } from "@/components/whole-number-settings-form";

/** The request limit, for system administrators: how many requests one network address may send a minute. */
export function RequestLimitSection() {
  const limitRes = useResource((api) => api.requestLimit.get(), [], { fallback: "Failed to load the request limit" });

  return (
    <LoadedSettings resource={limitRes}>
      {(limit) => (
        <WholeNumberSettingsForm
          fields={[
            {
              name: "per_minute",
              label: "Requests per network address",
              description: "Many people behind one office address share it.",
              unit: "a minute",
              bounds: "10 to 10000",
            },
          ]}
          values={limit}
          save={(api, values) => api.requestLimit.set(values)}
          sentence={(l) => `One network address may send ${l.per_minute} requests a minute.`}
          fallback="Failed to save the request limit"
        />
      )}
    </LoadedSettings>
  );
}
