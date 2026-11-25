"use client";

import { useState } from "react";
import Link from "next/link";
import { useAuth } from "@/components/auth-provider";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { CreateHubModal } from "@/components/create-hub-modal";
import { useHubs, WikiTopbar } from "@/components/shell";
import { HubMark } from "@/components/shell/hub-switcher";
import type { HubPublic } from "@/lib/api";
import { canCreateHub, isArchived } from "@/lib/permissions";
import { cn } from "@/lib/utils";

/** All hubs the person may open, as a list; the archived ones in a group of their own below. */
export default function DashboardPage() {
  const { user } = useAuth();
  const { hubs, status, error: loadError, add: addHub } = useHubs();
  const loadingHubs = status === "loading" && hubs.length === 0;
  const [showCreateModal, setShowCreateModal] = useState(false);
  const live = hubs.filter((h) => !isArchived(h));
  const archived = hubs.filter((h) => isArchived(h));

  /** The list of hubs holds the creator's hubs: the new hub joins it only if they are its hub administrator. */
  function handleHubCreated(hub: HubPublic, hubAdministratorId: string) {
    if (hubAdministratorId === user?.id) addHub(hub);
  }

  return (
    <>
      <WikiTopbar
        breadcrumbs={[{ label: "Hubs" }]}
        actions={
          canCreateHub(user) ? (
            <Button size="sm" variant="secondary" onClick={() => setShowCreateModal(true)}>
              <Icon name="add" className="text-[16px]" />
              New hub
            </Button>
          ) : undefined
        }
      />

      <main className="flex-1 overflow-y-auto bg-white">
        <div className="mx-auto max-w-[880px] px-8 py-8">
          <header className="mb-6">
            <h1 className="text-xl font-semibold text-fg">Welcome{user?.full_name ? `, ${user.full_name}` : ""}</h1>
            <p className="mt-1 text-sm text-fg-muted">Pick a hub to read its pages or ask its assistant.</p>
          </header>

          {showCreateModal && (
            <CreateHubModal onClose={() => setShowCreateModal(false)} onCreated={handleHubCreated} />
          )}

          {loadingHubs ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-5 w-5" />
            </div>
          ) : loadError ? (
            <ErrorBanner message={loadError.message} />
          ) : hubs.length === 0 ? (
            <div className="rounded-lg border border-dashed border-line-strong px-6 py-10 text-center">
              <Icon name="grid_view" className="mb-2 text-[24px] text-fg-subtle" />
              <h2 className="text-sm font-medium text-fg">No hubs yet</h2>
              <p className="mt-0.5 text-sm text-fg-muted">Hubs will appear here once they are created by an administrator.</p>
            </div>
          ) : (
            <>
              {live.length > 0 && <HubList hubs={live} />}
              {archived.length > 0 && (
                <section aria-label="Archived hubs" className={cn(live.length > 0 && "mt-8")}>
                  <h2 className="mb-2 flex items-center gap-1.5 text-sm font-medium text-fg-muted">
                    <Icon name="inventory_2" className="text-[16px]" />
                    Archived
                  </h2>
                  <HubList hubs={archived} />
                </section>
              )}
            </>
          )}
        </div>
      </main>
    </>
  );
}

function HubList({ hubs }: { hubs: HubPublic[] }) {
  return (
    <ul className="overflow-hidden rounded-lg border border-line">
      {hubs.map((hub) => {
        const archived = isArchived(hub);
        return (
          <li key={hub.id} className="border-b border-line last:border-b-0">
            <Link
              href={`/hubs/${hub.id}`}
              className="flex h-12 items-center gap-3 px-3.5 transition-colors hover:bg-surface-subtle"
            >
              <HubMark name={hub.name} />
              <span className={cn("w-48 shrink-0 truncate text-sm font-medium", archived ? "text-fg-muted" : "text-fg")}>
                {hub.name}
              </span>
              <span className={cn("min-w-0 flex-1 truncate text-sm", archived || !hub.description ? "text-fg-subtle" : "text-fg-muted")}>
                {hub.description || "No description"}
              </span>
              <Icon name="chevron_right" className="shrink-0 text-[16px] text-fg-subtle" />
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
