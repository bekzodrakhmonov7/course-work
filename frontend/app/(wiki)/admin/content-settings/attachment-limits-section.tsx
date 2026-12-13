"use client";

import { AdminScreenFrame } from "@/components/shell";
import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm, type WholeNumberField } from "@/components/whole-number-settings-form";
import type { AttachmentLimits } from "@/lib/api";

const FIELDS: WholeNumberField<keyof AttachmentLimits>[] = [
  {
    name: "largest_attachment_mb",
    label: "Largest attachment, in MB",
    hint: "Whatever its type. An attachment uploaded before a change stays as it is.",
  },
  {
    name: "largest_unpacked_attachment_mb",
    label: "Largest an Office file may unpack to, in MB",
    hint: "A Word, Excel or PowerPoint file, by the sizes its archive declares.",
  },
];

/**
 * The attachment limits, for system administrators: the largest attachment, whatever its type, and the largest a
 * Word, Excel or PowerPoint file may unpack to, one each for the whole wiki. A change holds for uploads after it; an
 * attachment already uploaded stays as it is. The bounds are the server's: a value outside them is refused with its
 * sentence.
 */
export default function AttachmentLimitsPage() {
  const limitsRes = useResource((api) => api.attachmentLimits.get(), [], {
    fallback: "Failed to load the attachment limits",
  });

  return (
    <AdminScreenFrame
      segment="attachment-limits"
      intro="The largest file an editor may upload, and the largest a Word, Excel or PowerPoint file may unpack to."
    >
      <Loaded resource={limitsRes}>
        {(limits) => (
          <WholeNumberSettingsForm
            fields={FIELDS}
            values={limits}
            save={(api, values) => api.attachmentLimits.set(values)}
            savedSentence={(l) =>
              `A file uploaded from now on may have ${l.largest_attachment_mb} MB, and an Office file may unpack to ` +
              `${l.largest_unpacked_attachment_mb} MB.`
            }
            fallback="Failed to save the attachment limits"
          />
        )}
      </Loaded>
    </AdminScreenFrame>
  );
}
