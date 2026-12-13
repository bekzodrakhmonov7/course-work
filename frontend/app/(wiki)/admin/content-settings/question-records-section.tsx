"use client";

import { LoadedSettings } from "@/components/settings-sections";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm } from "@/components/whole-number-settings-form";
import { howMany } from "@/lib/deleted-pages";

/**
 * The period of question records, for system administrators: for how many days the wiki keeps the record of a
 * question, one for the whole wiki. A change holds for records made after it. The bounds are the server's: a value
 * outside them is refused with its sentence.
 */
export function QuestionRecordsSection() {
  const periodRes = useResource((api) => api.questionRecordsPeriod.get(), [], {
    fallback: "Failed to load the period of question records",
  });

  return (
    <LoadedSettings resource={periodRes}>
      {(period) => (
        <WholeNumberSettingsForm
          fields={[{ name: "kept_days", label: "A question record is kept for", unit: "days" }]}
          values={period}
          save={(api, values) => api.questionRecordsPeriod.set(values.kept_days)}
          sentence={(p) => `The record of a question asked from now on is kept for ${howMany(p.kept_days, "day")}.`}
          fallback="Failed to save the period of question records"
        />
      )}
    </LoadedSettings>
  );
}
