"use client";

import { AdminScreenFrame } from "@/components/shell";
import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm } from "@/components/whole-number-settings-form";

/** The request limit, for system administrators: how many requests one network address may send a minute. */
export default function RequestLimitPage() {
  const limitRes = useResource((api) => api.requestLimit.get(), [], { fallback: "Failed to load the request limit" });

  return (
    <AdminScreenFrame
      segment="request-limit"
      intro="How many requests one network address may send a minute; past it the wiki refuses until the minute is over."
    >
      <Loaded resource={limitRes}>
        {(limit) => (
          <WholeNumberSettingsForm
            fields={[
              {
                name: "per_minute",
                label: "Requests one network address may send a minute",
                hint: "From 10 to 10000. Many people behind one office address share it.",
              },
            ]}
            values={limit}
            save={(api, values) => api.requestLimit.set(values)}
            savedSentence={(l) => `From the next request, one address may send ${l.per_minute} requests a minute.`}
            fallback="Failed to save the request limit"
          />
        )}
      </Loaded>
    </AdminScreenFrame>
  );
}
