"use client";

import { useState, type FormEvent } from "react";
import { AdminScreenFrame } from "@/components/shell";
import { useApiClient } from "@/components/shell/use-api-client";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Input } from "@/components/ui/input";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import type { AttachmentLimits } from "@/lib/api";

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
      <Loaded resource={limitsRes}>{(limits) => <LimitsForm limits={limits} />}</Loaded>
    </AdminScreenFrame>
  );
}

function LimitsForm({ limits }: { limits: AttachmentLimits }) {
  const api = useApiClient();
  const [largestTyped, setLargestTyped] = useState(String(limits.largest_attachment_mb));
  const [unpackedTyped, setUnpackedTyped] = useState(String(limits.largest_unpacked_attachment_mb));
  // The limits the last save set, to say so.
  const [saved, setSaved] = useState<AttachmentLimits | null>(null);

  const save = useAsyncAction(
    async () => {
      setSaved(null);
      // Sent as typed: an empty or a fractional number is the server's to refuse.
      setSaved(
        await api.attachmentLimits.set({
          largest_attachment_mb: asTyped(largestTyped),
          largest_unpacked_attachment_mb: asTyped(unpackedTyped),
        })
      );
    },
    { fallback: "Failed to save the attachment limits" }
  );

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void save.run();
  }

  return (
    <form onSubmit={onSubmit} noValidate className="max-w-md space-y-4 rounded-lg border border-line bg-white p-6">
      <ErrorBanner message={save.error} />
      <Input
        label="Largest attachment, in MB"
        type="number"
        min={1}
        value={largestTyped}
        onChange={(e) => setLargestTyped(e.target.value)}
        hint="Whatever its type. An attachment uploaded before a change stays as it is."
      />
      <Input
        label="Largest an Office file may unpack to, in MB"
        type="number"
        min={1}
        value={unpackedTyped}
        onChange={(e) => setUnpackedTyped(e.target.value)}
        hint="A Word, Excel or PowerPoint file, by the sizes its archive declares."
      />
      {saved !== null && (
        <p role="status" className="text-sm text-fg">
          A file uploaded from now on may have {saved.largest_attachment_mb} MB, and an Office file may unpack to{" "}
          {saved.largest_unpacked_attachment_mb} MB.
        </p>
      )}
      <Button type="submit" disabled={save.pending}>
        Save
      </Button>
    </form>
  );
}

function asTyped(typed: string): number {
  return Number(typed.trim() === "" ? NaN : typed);
}
