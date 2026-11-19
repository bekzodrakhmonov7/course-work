"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useActiveHub, useApiClient, useNeedsAttention, useRequireAccess, WikiTopbar } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Spinner } from "@/components/ui/spinner";
import { useAsyncAction } from "@/components/ui/use-async-action";
import type { ApiClient, NeedsAttentionEntry } from "@/lib/api";
import { canActOnNeedsAttention, canSeeNeedsAttention } from "@/lib/permissions";
import { displayName, formatDate } from "@/lib/utils";

/** What an entry is called: the page's version, or the file's on the page. */
const nameOf = (entry: NeedsAttentionEntry) =>
  `${entry.attachment_name ? `${entry.attachment_name} on ` : ""}${entry.page_title}, version ${entry.version_number}`;

/**
 * The hub's failed versions that are the newest of their page or attachment, for its hub administrators, each with
 * "Try again" and "Take off the list"; read-only in an archived hub.
 */
export default function NeedsAttentionPage() {
  const { hubId } = useParams<{ hubId: string }>();
  const { hub, myRole } = useActiveHub();
  const allowed = useRequireAccess(canSeeNeedsAttention(myRole), `/hubs/${hubId}`);
  const mayAct = canActOnNeedsAttention(myRole, hub);
  const api = useApiClient();
  const list = useNeedsAttention();
  // Either action takes the entry off the list for now, so the list is read again after it.
  const act = useAsyncAction(
    async (action: (client: ApiClient) => Promise<unknown>) => {
      await action(api);
      await list.reload();
    },
    { fallback: "The action failed" }
  );

  if (!allowed) return null;

  const tryAgain = (entry: NeedsAttentionEntry) => (client: ApiClient) =>
    entry.attachment_id === null
      ? client.pages.tryAgain(hubId, entry.page_id, entry.version_id)
      : client.attachments.tryAgain(hubId, entry.page_id, entry.attachment_id, entry.version_number);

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
                ? "Versions whose indexing failed. One taken off the list stays failed."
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
                    <p className="text-[13px] text-[#BA1A1A]">{entry.reason}</p>
                  </div>
                  {mayAct && (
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
    </>
  );
}
