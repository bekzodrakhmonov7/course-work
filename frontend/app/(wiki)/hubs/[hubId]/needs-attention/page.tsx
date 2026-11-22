"use client";

import { useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useActiveHub, useApiClient, useNeedsAttention, useRequireAccess, WikiTopbar } from "@/components/shell";
import { IndexStatusPill, ScanFragmentInContext } from "@/components/index-status";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { FormModal } from "@/components/ui/form-modal";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { useAsyncAction } from "@/components/ui/use-async-action";
import type { ApiClient, IndexStatusPublic, NeedsAttentionEntry } from "@/lib/api";
import { canActOnNeedsAttention, canSeeNeedsAttention } from "@/lib/permissions";
import { displayName, formatDate } from "@/lib/utils";

/** What an entry is called: the page's version, or the file's on the page. */
const nameOf = (entry: NeedsAttentionEntry) =>
  `${entry.attachment_name ? `${entry.attachment_name} on ` : ""}${entry.page_title}, version ${entry.version_number}`;

/**
 * The hub's failed and held versions that are the newest of their page or attachment, for its hub administrators: a
 * failed one with "Try again" and "Take off the list", a held one with the fragments the content scan matched in their
 * passages, "Approve" and "Reject"; read-only in an archived hub.
 */
export default function NeedsAttentionPage() {
  const { hubId } = useParams<{ hubId: string }>();
  const { hub, myRole } = useActiveHub();
  const allowed = useRequireAccess(canSeeNeedsAttention(myRole), `/hubs/${hubId}`);
  const mayAct = canActOnNeedsAttention(myRole, hub);
  const api = useApiClient();
  const list = useNeedsAttention();
  // Either action takes the entry off the list for now, so the list is read again after it; also after a refusal, as
  // when a newer save overtook a held version, which is then no longer on the list.
  const act = useAsyncAction(
    async (action: (client: ApiClient) => Promise<unknown>) => {
      try {
        await action(api);
      } finally {
        await list.reload();
      }
    },
    { fallback: "The action failed" }
  );
  const [rejecting, setRejecting] = useState<NeedsAttentionEntry | null>(null);

  if (!allowed) return null;

  const tryAgain = (entry: NeedsAttentionEntry) => (client: ApiClient) =>
    entry.attachment_id === null
      ? client.pages.tryAgain(hubId, entry.page_id, entry.version_id)
      : client.attachments.tryAgain(hubId, entry.page_id, entry.attachment_id, entry.version_id);

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: hub.name, href: `/hubs/${hubId}` },
          { label: "Needs attention" },
        ]}
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-5xl space-y-4">
          <div>
            <h1 className="text-2xl font-semibold text-[#0B1C30]">Needs attention</h1>
            <p className="mt-1 text-[13px] text-[#737686]">
              {mayAct
                ? "Versions whose indexing failed, and versions the content scan holds. One taken off the list stays failed."
                : "Nothing is tried again or taken off the list while the hub is archived."}
            </p>
          </div>
          {act.error && <ErrorBanner message={act.error} />}
          {list.status === "error" ? (
            <ErrorBanner message={list.error.message} />
          ) : list.status === "loading" ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : list.data.length === 0 ? (
            <p className="text-[13px] text-[#737686]">Nothing needs attention.</p>
          ) : (
            <ul className="divide-y divide-[#C3C6D7] rounded-lg border border-[#C3C6D7] bg-white">
              {list.data.map((entry) => (
                <li key={entry.version_id} aria-label={nameOf(entry)} className="flex items-center gap-4 px-5 py-3">
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm font-medium text-[#0B1C30]">
                      {entry.attachment_name && <>{entry.attachment_name} on </>}
                      <Link
                        href={`/hubs/${hubId}/pages/${entry.page_id}`}
                        className="hover:text-[#2563EB] hover:underline"
                      >
                        {entry.page_title}
                      </Link>
                      , version {entry.version_number}
                    </p>
                    <p className="text-[12px] text-[#737686]">
                      Saved by {displayName(entry.saved_by)} on {formatDate(entry.saved_at)}
                    </p>
                    {entry.state === "held" ? (
                      <div className="mt-1 space-y-1">
                        <IndexStatusPill status={heldStatus(entry)} />
                        {entry.fragments.map((fragment, i) => (
                          <ScanFragmentInContext key={i} fragment={fragment} />
                        ))}
                      </div>
                    ) : (
                      <p className="text-[13px] text-[#BA1A1A]">{entry.reason}</p>
                    )}
                  </div>
                  {mayAct && entry.state === "held" && (
                    <>
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={act.pending}
                        onClick={() => void act.run((client) => client.needsAttention.approve(hubId, entry.version_id))}
                      >
                        Approve
                      </Button>
                      <Button variant="secondary" size="sm" disabled={act.pending} onClick={() => setRejecting(entry)}>
                        Reject
                      </Button>
                    </>
                  )}
                  {mayAct && entry.state === "failed" && (
                    <>
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={act.pending}
                        onClick={() => void act.run(tryAgain(entry))}
                      >
                        Try again
                      </Button>
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={act.pending}
                        onClick={() => void act.run((client) => client.needsAttention.takeOff(hubId, entry.version_id))}
                      >
                        Take off the list
                      </Button>
                    </>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      </main>
      {rejecting && (
        <RejectModal
          entry={rejecting}
          onClose={() => setRejecting(null)}
          onReject={async (note) => {
            await api.needsAttention.reject(hubId, rejecting.version_id, note);
            setRejecting(null);
            await list.reload();
          }}
        />
      )}
    </>
  );
}

/** The pill of a held entry: the list serves its state and its fragments, not a whole index status. */
const heldStatus = (entry: NeedsAttentionEntry): IndexStatusPublic => ({
  state: "held",
  version_id: entry.version_id,
  saved_at: entry.saved_at,
  reason: null,
  delayed: false,
  next_attempt_at: null,
  fragments: [],
  note: null,
  waiting_for_embedding_model: false,
});

/** Rejects a held version as a whole, with a short note to its editor if the hub administrator wishes. */
function RejectModal({
  entry,
  onClose,
  onReject,
}: {
  entry: NeedsAttentionEntry;
  onClose: () => void;
  onReject: (note: string | null) => Promise<void>;
}) {
  const [note, setNote] = useState("");
  return (
    <FormModal
      title="Reject version"
      isOpen
      onClose={onClose}
      onSubmit={() => onReject(note.trim() || null)}
      submitLabel="Reject version"
      pendingLabel="Rejecting..."
      errorFallback="Could not reject the version"
    >
      <p className="text-sm text-[#434655]">
        {nameOf(entry)} never becomes current. It stays in the history, marked rejected, and the editor&apos;s next edit
        starts from the version before it.
      </p>
      <Input
        id="rejection-note"
        label="Note to the editor (optional)"
        value={note}
        maxLength={500}
        onChange={(e) => setNote(e.target.value)}
      />
    </FormModal>
  );
}
