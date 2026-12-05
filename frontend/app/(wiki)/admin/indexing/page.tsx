"use client";

import { useState } from "react";
import { useApi, useAuth } from "@/components/auth-provider";
import { useRequireAccess, WikiTopbar } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Table, Tbody, Td, Th, Thead, Tr } from "@/components/ui/table";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import { howMany } from "@/lib/deleted-pages";
import { canSeeAdminArea } from "@/lib/permissions";
import { parseApiDate, timeAgo } from "@/lib/utils";

/**
 * The indexing overview, for system administrators: for every hub, how many versions wait, how many are delayed
 * and why, how far a rebuild has come, whether the hub is without its embedding model, and how many current versions
 * wait for it, apart from the rebuild. Numbers and causes only, nothing of a hub's content (ADR-0008).
 * "Try delayed work now" makes every delayed version due at once, for when the cause has been repaired.
 */
export default function IndexingPage() {
  const { user } = useAuth();
  const api = useApi();
  const allowed = useRequireAccess(canSeeAdminArea(user), "/dashboard");
  // Load nothing while the redirect is pending; a denied caller would only get a 403.
  const overviewRes = useResource((api) => api.indexing.overview(), [], {
    fallback: "Failed to load the indexing overview",
    enabled: allowed,
  });
  // How many delayed versions the last hurry made due.
  const [hurried, setHurried] = useState<number | null>(null);
  const hurry = useAsyncAction(
    async () => {
      if (!api) return;
      setHurried((await api.indexing.hurry()).hurried);
      await overviewRes.reload();
    },
    { fallback: "Failed to try the delayed work" }
  );

  if (!allowed) return null;

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Administration", href: "/admin/users" },
          { label: "Indexing" },
        ]}
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-6xl">
          <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
            <div>
              <h1 className="text-xl font-semibold text-fg">Indexing</h1>
              <p className="mt-1 text-sm text-fg-muted">
                How far the indexing of every hub has come. A delayed version is tried again on its own; once the
                cause is repaired, it can be tried now.
              </p>
            </div>
            <Button onClick={() => void hurry.run()} disabled={hurry.pending}>
              Try delayed work now
            </Button>
          </div>

          <ErrorBanner message={hurry.error} />
          {hurried !== null && (
            <p role="status" className="mb-4 text-sm text-fg">
              {`${howMany(hurried, "delayed version")} tried again now.`}
            </p>
          )}

          <Loaded resource={overviewRes}>
            {(overview) =>
              overview.hubs.length === 0 ? (
                <div className="rounded-lg border border-line bg-white py-12 text-center">
                  <p className="text-sm text-fg-muted">No hubs yet.</p>
                </div>
              ) : (
                <Table>
                  <Thead>
                    <Tr>
                      <Th>Hub</Th>
                      <Th>Waiting</Th>
                      <Th>Delayed</Th>
                      <Th>Why</Th>
                      <Th>Delayed since</Th>
                      <Th>Rebuild</Th>
                      <Th>Search</Th>
                    </Tr>
                  </Thead>
                  <Tbody>
                    {overview.hubs.map((hub) => (
                      <Tr key={hub.id}>
                        <Td>
                          <span className="text-sm font-medium text-fg">{hub.name}</span>
                        </Td>
                        <Td className="text-fg-muted">{hub.waiting}</Td>
                        <Td className={hub.delayed ? "font-semibold text-danger" : "text-fg-muted"}>{hub.delayed}</Td>
                        <Td className="text-sm text-fg-muted">
                          {hub.delay_reasons.length === 0 ? (
                            "—"
                          ) : (
                            <ul>
                              {hub.delay_reasons.map(({ reason, versions }) => (
                                <li key={reason}>{`${reason} (${versions})`}</li>
                              ))}
                            </ul>
                          )}
                        </Td>
                        <Td className="text-sm text-fg-muted">
                          {hub.oldest_delayed_saved_at ? (
                            <time
                              dateTime={hub.oldest_delayed_saved_at}
                              title={parseApiDate(hub.oldest_delayed_saved_at).toLocaleString()}
                            >
                              {timeAgo(hub.oldest_delayed_saved_at)}
                            </time>
                          ) : (
                            "—"
                          )}
                        </Td>
                        <Td className="text-sm text-fg-muted">
                          {hub.rebuild
                            ? `${hub.rebuild.done} of ${howMany(hub.rebuild.done + hub.rebuild.left, "version")} done`
                            : "—"}
                        </Td>
                        <Td
                          className={
                            hub.without_embedding_model
                              ? "text-sm font-semibold text-fg"
                              : "text-sm text-fg-muted"
                          }
                        >
                          {hub.without_embedding_model ? "Unavailable: new versions wait for its embedding model" : "—"}
                        </Td>
                      </Tr>
                    ))}
                  </Tbody>
                </Table>
              )
            }
          </Loaded>
        </div>
      </main>
    </>
  );
}
