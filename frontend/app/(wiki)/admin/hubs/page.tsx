"use client";

import { useState, type ReactNode } from "react";
import { useApi, useAuth } from "@/components/auth-provider";
import { useHubs, useRequireAccess, WikiTopbar } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { FormModal } from "@/components/ui/form-modal";
import { Select } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { ArchivedBadge } from "@/components/ui/archived-badge";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Table, Thead, Tbody, Tr, Th, Td } from "@/components/ui/table";
import { useResource } from "@/components/ui/use-resource";
import type { ApiClient, HubDirectoryEntry } from "@/lib/api";
import { canSeeAdminArea, isArchived } from "@/lib/permissions";
import { formatDate } from "@/lib/utils";
import { activeUserOptions } from "@/lib/user-options";
import { POLICY_LABELS } from "@/components/create-hub-modal";

/**
 * The hub directory: every hub, for system administrators. It shows a hub's name, description, model policy and
 * embedding model, whether it has an active hub administrator and whether it is archived, and nothing else:
 * no content, no members, and no link into the hub, which the reader may not be a member of.
 *
 * For a hub without an active hub administrator, and only for such a hub, it offers naming one:
 * the only way the global role reaches into a hub (ADR 0008).
 *
 * It is where a hub is archived and brought back. Both act on the hub as a whole, as creating does,
 * and need no membership of it.
 */
export default function HubDirectoryPage() {
  const { user } = useAuth();
  const allowed = useRequireAccess(canSeeAdminArea(user), "/dashboard");
  // Load nothing while the redirect is pending; a denied caller would only get a 403.
  const hubsRes = useResource((api) => api.hubs.directory(), [], {
    fallback: "Failed to load the hub directory",
    enabled: allowed,
  });

  const { refresh: refreshMyHubs } = useHubs();
  const [naming, setNaming] = useState<HubDirectoryEntry | null>(null);
  const [archiving, setArchiving] = useState<HubDirectoryEntry | null>(null);
  const [bringingBack, setBringingBack] = useState<HubDirectoryEntry | null>(null);

  /** Archived, brought back or refused, the hub may no longer be as the page or the reader's own list of hubs shows it. */
  function hubChanged() {
    void hubsRes.reload();
    void refreshMyHubs();
  }

  if (!allowed) return null;

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: "Admin", href: "/admin/users" },
          { label: "Hub directory" },
        ]}
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-6xl">
          <div className="mb-6">
            <h1 className="text-2xl font-semibold text-[#0B1C30]">Hub directory</h1>
            <p className="mt-1 text-[13px] text-[#737686]">
              Every hub in the wiki. A hub&apos;s pages and members are visible only to its members.
            </p>
          </div>

          {hubsRes.status === "loading" ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : hubsRes.status === "error" ? (
            <ErrorBanner message={hubsRes.error.message} />
          ) : hubsRes.data.length === 0 ? (
            <div className="rounded-lg border border-[#C3C6D7] bg-white py-12 text-center">
              <p className="text-sm text-[#737686]">No hubs yet.</p>
            </div>
          ) : (
            <Table>
              <Thead>
                <Tr>
                  <Th>Name</Th>
                  <Th>Description</Th>
                  <Th>Model policy</Th>
                  <Th>Embedding model</Th>
                  <Th>Hub administrator</Th>
                  <Th>Archived</Th>
                </Tr>
              </Thead>
              <Tbody>
                {hubsRes.data.map((hub) => (
                  <Tr key={hub.id}>
                    <Td>
                      <span className="text-sm font-medium text-[#0B1C30]">{hub.name}</span>
                    </Td>
                    <Td className="text-[#434655]">{hub.description || "—"}</Td>
                    <Td className="text-[#434655]">{POLICY_LABELS[hub.policy]}</Td>
                    <Td className="text-[#434655]">{`${hub.embedding_model.name} (${hub.embedding_model.provider})`}</Td>
                    <Td>
                      {hub.has_active_hub_administrator ? (
                        <span className="inline-flex items-center rounded-full bg-[#DBE1FF] px-2.5 py-0.5 text-[12px] font-semibold text-[#2563EB]">
                          Active
                        </span>
                      ) : (
                        <div className="flex flex-wrap items-center gap-3">
                          <span className="inline-flex items-center gap-1 rounded-full bg-[#FFDAD6] px-2.5 py-0.5 text-[12px] font-semibold text-[#BA1A1A]">
                            <Icon name="warning" className="text-[14px]" />
                            No active hub administrator
                          </span>
                          <Button variant="secondary" size="sm" onClick={() => setNaming(hub)}>
                            Name hub administrator
                          </Button>
                        </div>
                      )}
                    </Td>
                    <Td>
                      <div className="flex flex-wrap items-center gap-3">
                        {isArchived(hub) ? (
                          <>
                            <span className="text-[13px] text-[#434655]">
                              <ArchivedBadge className="mr-1" />{" "}
                              {hub.archived_by_name ? `by ${hub.archived_by_name} ` : ""}on {formatDate(hub.archived_at)}
                            </span>
                            <Button variant="secondary" size="sm" onClick={() => setBringingBack(hub)}>
                              Bring back
                            </Button>
                          </>
                        ) : (
                          <>
                            <span className="text-[13px] text-[#737686]">Not archived</span>
                            <Button variant="secondary" size="sm" onClick={() => setArchiving(hub)}>
                              Archive
                            </Button>
                          </>
                        )}
                      </div>
                    </Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          )}
        </div>
      </main>

      {naming && (
        <NameHubAdministratorModal
          hub={naming}
          onClose={() => setNaming(null)}
          // Named or refused, the hub may no longer be as the page shows it.
          onSettled={() => void hubsRes.reload()}
          onNamed={(userId) => {
            // The system administrator became a member: the sidebar and the dashboard list the hub now.
            if (userId === user?.id) void refreshMyHubs();
          }}
        />
      )}
      {archiving && (
        <ConfirmModal
          title="Archive hub"
          submitLabel="Archive"
          pendingLabel="Archiving..."
          errorFallback="Failed to archive the hub"
          act={(api) => api.hubs.archive(archiving.id)}
          onClose={() => setArchiving(null)}
          onSettled={hubChanged}
        >
          Archive {archiving.name}? Its members will still read it, but nobody will change its pages or
          attachments, and the assistant will take no question in it. Any system administrator can bring it back.
        </ConfirmModal>
      )}
      {bringingBack && (
        <ConfirmModal
          title="Bring hub back"
          submitLabel="Bring back"
          pendingLabel="Bringing back..."
          errorFallback="Failed to bring the hub back"
          act={(api) => api.hubs.bringBack(bringingBack.id)}
          onClose={() => setBringingBack(null)}
          onSettled={hubChanged}
        >
          Bring {bringingBack.name} back? It will be a hub like any other again: its editors will change its pages
          and attachments, and the assistant will answer from it.
        </ConfirmModal>
      )}
    </>
  );
}

/** A plain confirmation of an act on a hub that can be undone: a question and two buttons, nothing to type. */
function ConfirmModal({
  title,
  submitLabel,
  pendingLabel,
  errorFallback,
  act,
  onClose,
  onSettled,
  children,
}: {
  title: string;
  submitLabel: string;
  pendingLabel: string;
  errorFallback: string;
  act: (api: ApiClient) => Promise<unknown>;
  onClose: () => void;
  onSettled: () => void;
  children: ReactNode;
}) {
  const api = useApi();

  async function handleSubmit() {
    if (!api) return;
    try {
      await act(api);
    } finally {
      onSettled();
    }
  }

  return (
    <FormModal
      title={title}
      isOpen
      onClose={onClose}
      onSubmit={handleSubmit}
      submitLabel={submitLabel}
      pendingLabel={pendingLabel}
      errorFallback={errorFallback}
    >
      <p className="text-sm text-[#434655]">{children}</p>
    </FormModal>
  );
}

function NameHubAdministratorModal({
  hub,
  onClose,
  onSettled,
  onNamed,
}: {
  hub: HubDirectoryEntry;
  onClose: () => void;
  onSettled: () => void;
  onNamed: (userId: string) => void;
}) {
  const api = useApi();
  const [userId, setUserId] = useState("");
  const usersRes = useResource((client) => client.users.list(), [], { fallback: "Failed to load users" });

  const options = activeUserOptions(usersRes.data ?? []);

  async function handleSubmit() {
    if (!api) return;
    try {
      await api.hubs.nameHubAdministrator(hub.id, userId);
    } finally {
      onSettled();
    }
    onNamed(userId);
  }

  return (
    <FormModal
      title={`Name a hub administrator for ${hub.name}`}
      isOpen
      onClose={onClose}
      onSubmit={handleSubmit}
      submitLabel="Name"
      pendingLabel="Naming..."
      disabled={!userId}
      errorFallback="Failed to name the hub administrator"
    >
      <ErrorBanner message={usersRes.error?.message ?? ""} />
      <Select
        label="User"
        placeholder="Select a user"
        options={options}
        value={userId}
        onChange={(e) => setUserId(e.target.value)}
      />
      <p className="flex items-start gap-1.5 text-[13px] text-[#737686]">
        <Icon name="info" className="mt-0.5 text-[16px]" />
        The user becomes a member of the hub with the hub role of hub administrator. You may name yourself.
      </p>
    </FormModal>
  );
}
