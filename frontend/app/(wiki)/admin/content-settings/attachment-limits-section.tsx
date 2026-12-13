"use client";

import { LoadedSettings } from "@/components/settings-sections";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm, type WholeNumberField } from "@/components/whole-number-settings-form";
import type { AttachmentLimits } from "@/lib/api";

const FIELDS: WholeNumberField<keyof AttachmentLimits>[] = [
  { name: "largest_attachment_mb", label: "Largest attachment", unit: "MB" },
  {
    name: "largest_unpacked_attachment_mb",
    label: "Largest an Office file may unpack to",
    description: "A Word, Excel or PowerPoint file, by the sizes its archive declares.",
    unit: "MB",
  },
];

/**
 * The attachment limits, for system administrators: the largest attachment, whatever its type, and the largest a
 * Word, Excel or PowerPoint file may unpack to, one each for the whole wiki. A change holds for uploads after it; an
 * attachment already uploaded stays as it is. The bounds are the server's: a value outside them is refused with its
 * sentence.
 */
export function AttachmentLimitsSection() {
  const limitsRes = useResource((api) => api.attachmentLimits.get(), [], {
    fallback: "Failed to load the attachment limits",
  });

  return (
    <LoadedSettings resource={limitsRes}>
      {(limits) => (
        <WholeNumberSettingsForm
          fields={FIELDS}
          values={limits}
          save={(api, values) => api.attachmentLimits.set(values)}
          sentence={(l) =>
            `A file uploaded from now on may have ${l.largest_attachment_mb} MB, and an Office file may unpack to ` +
            `${l.largest_unpacked_attachment_mb} MB.`
          }
          fallback="Failed to save the attachment limits"
        />
      )}
    </LoadedSettings>
  );
}
