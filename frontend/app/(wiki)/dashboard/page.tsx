"use client";

import { useState } from "react";
import Link from "next/link";
import { useAuth } from "@/components/auth-provider";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { ErrorBanner } from "@/components/ui/error-banner";
import { CreateHubModal } from "@/components/create-hub-modal";
import { useHubs, WikiTopbar } from "@/components/shell";
import type { HubPublic } from "@/lib/api";
import { canCreateHub } from "@/lib/permissions";

export default function DashboardPage() {
  const { user } = useAuth();
  const { hubs, status, error: loadError, add: addHub } = useHubs();
  const loadingHubs = status === "loading" && hubs.length === 0;
  const [showCreateModal, setShowCreateModal] = useState(false);

  /** The list of hubs holds the creator's hubs: the new hub joins it only if they are its hub administrator. */
  function handleHubCreated(hub: HubPublic, hubAdministratorId: string) {
    if (hubAdministratorId === user?.id) addHub(hub);
  }

  return (
    <>
      <WikiTopbar
        breadcrumbs={[{ label: "Home" }]}
        actions={
          canCreateHub(user) ? (
            <button
              onClick={() => setShowCreateModal(true)}
              className="flex items-center gap-2 rounded-lg bg-[#2563EB] px-3 py-1.5 text-[13px] font-semibold text-white shadow-sm transition-all hover:bg-[#1D4ED8] hover:shadow-md"
            >
              <Icon name="add" className="text-[18px]" />
              Create Hub
            </button>
          ) : undefined
        }
      />

      <main className="flex-1 overflow-y-auto bg-[#F8F9FF]">
        <div className="mx-auto max-w-[1280px] px-4 py-6">
          <div className="mb-6">
            <h1 className="text-xl font-semibold text-[#0B1C30]">
              Welcome{user?.full_name ? `, ${user.full_name}` : ""}
            </h1>
            <p className="mt-1 text-[13px] text-[#737686]">
              Select a hub to browse its pages and knowledge base.
            </p>
          </div>

          {showCreateModal && (
            <CreateHubModal onClose={() => setShowCreateModal(false)} onCreated={handleHubCreated} />
          )}

          {loadingHubs ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : loadError ? (
            <ErrorBanner message={loadError.message} />
          ) : hubs.length === 0 ? (
            <EmptyState />
          ) : (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
              {hubs.map((hub) => (
                <HubCard key={hub.id} hub={hub} />
              ))}
              {canCreateHub(user) && (
                <button
                  onClick={() => setShowCreateModal(true)}
                  className="group flex flex-col items-center justify-center h-full min-h-[160px] rounded-lg border-2 border-dashed border-[#C3C6D7] bg-white p-3.5 transition-all hover:border-[#2563EB] hover:bg-[#F2F3FF]"
                >
                  <div className="flex h-9 w-9 items-center justify-center rounded-full bg-[#E2E7FF] mb-3 group-hover:bg-[#2563EB] group-hover:text-white transition-colors">
                    <Icon name="add" className="text-[20px] text-[#2563EB] group-hover:text-white" />
                  </div>
                  <span className="text-sm font-medium text-[#737686] group-hover:text-[#2563EB] transition-colors">
                    Create New Hub
                  </span>
                </button>
              )}
            </div>
          )}
        </div>
      </main>
    </>
  );
}

function HubCard({ hub }: { hub: HubPublic }) {
  return (
    <Link
      href={`/hubs/${hub.id}`}
      className="group flex h-full flex-col rounded-lg border border-border bg-white p-3.5 transition-all hover:border-primary hover:shadow-[0_4px_6px_-1px_rgba(0,0,0,0.1)]"
    >
      <div className="mb-3 flex items-center justify-between">
        <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-primary/10">
          <Icon name="hub" className="text-primary text-xl" />
        </div>
        {hub.archived_at && (
          <span className="rounded-full bg-[#E2E7FF] px-2.5 py-0.5 text-[12px] font-semibold text-[#434655]">
            Archived
          </span>
        )}
      </div>
      <div className="flex-grow">
        <h2 className="mb-1 text-base font-semibold text-foreground group-hover:text-primary transition-colors">
          {hub.name}
        </h2>
        {hub.description ? (
          <p className="line-clamp-2 text-[13px] text-secondary">
            {hub.description}
          </p>
        ) : (
          <p className="text-[13px] italic text-secondary">No description</p>
        )}
      </div>
      <div className="mt-4 flex items-center justify-end border-t border-border/50 pt-3">
        <Icon name="chevron_right" className="text-primary -translate-x-0 opacity-0 transition-all group-hover:translate-x-0 group-hover:opacity-100" />
      </div>
    </Link>
  );
}

function EmptyState() {
  return (
    <div className="rounded-lg border border-border bg-white p-8 text-center">
      <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-primary/10">
        <Icon name="hub" className="text-primary text-3xl" />
      </div>
      <h2 className="text-lg font-semibold text-foreground">No hubs yet</h2>
      <p className="mt-1 text-[13px] text-secondary">
        Hubs will appear here once they are created by an administrator.
      </p>
    </div>
  );
}
