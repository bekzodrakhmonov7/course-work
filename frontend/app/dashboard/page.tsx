"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Image from "next/image";
import Link from "next/link";
import { useAuth } from "@/components/auth-provider";
import { Spinner } from "@/components/ui/spinner";
import { Icon } from "@/components/ui/icon";
import { CreateHubModal } from "@/components/create-hub-modal";
import { fetchHubs, type HubPublic } from "@/lib/api";

export default function DashboardPage() {
  const router = useRouter();
  const { user, isLoading, clearSession, token } = useAuth();
  const [hubs, setHubs] = useState<ReadonlyArray<HubPublic>>([]);
  const [loadingHubs, setLoadingHubs] = useState(true);
  const [showCreateModal, setShowCreateModal] = useState(false);

  useEffect(() => {
    if (!isLoading && !user) {
      router.push("/login");
    }
  }, [user, isLoading, router]);

  useEffect(() => {
    if (!token) return;
    setLoadingHubs(true);
    fetchHubs(token)
      .then(setHubs)
      .catch(() => {})
      .finally(() => setLoadingHubs(false));
  }, [token]);

  function handleHubCreated(hub: HubPublic) {
    setHubs((prev) => [hub, ...prev]);
  }

  if (isLoading) {
    return (
      <div className="flex min-h-dvh items-center justify-center bg-surface">
        <Spinner className="h-8 w-8" />
      </div>
    );
  }

  if (!user) return null;

  return (
    <div className="min-h-dvh bg-[#F1F5F9] flex flex-col">
      <header className="sticky top-0 z-50 flex h-12 items-center justify-between border-b border-[#C3C6D7] bg-white px-4">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-[#EBF1FF] overflow-hidden">
            <Image
              src="/logo.svg"
              alt="Course Work"
              width={28}
              height={28}
              className="object-contain"
            />
          </div>
          <span className="text-base font-bold text-[#0B1C30]">
            Course Work
          </span>
        </div>
        <div className="flex items-center gap-4">
          <span className="hidden text-[13px] text-[#737686] sm:block">
            {user.email}
          </span>
          <button
            onClick={() => {
              clearSession();
              router.push("/login");
            }}
            className="group flex items-center gap-1 rounded-lg px-2.5 py-1 text-[13px] text-[#737686] transition-colors hover:bg-[#F2F3FF]"
          >
            <Icon name="logout" className="text-[18px] transition-transform group-hover:translate-x-0.5" />
            Sign out
          </button>
        </div>
      </header>

      <main className="flex-1 pt-12">
        <div className="mx-auto max-w-[1280px] px-4 py-6">
          <div className="mb-6 flex flex-col md:flex-row md:items-end justify-between gap-4">
            <div>
              <h1 className="text-xl font-semibold text-[#0B1C30]">
                Welcome{user.full_name ? `, ${user.full_name}` : ""}
              </h1>
              <p className="mt-1 text-[13px] text-[#737686]">
                Select a hub to browse its pages and knowledge base.
              </p>
            </div>
            {user.is_superuser && (
              <button
                onClick={() => setShowCreateModal(true)}
                className="flex items-center gap-2 rounded-lg bg-[#2563EB] px-3 py-1.5 text-[13px] font-semibold text-white shadow-sm transition-all hover:bg-[#1D4ED8] hover:shadow-md"
              >
                <Icon name="add" className="text-[18px]" />
                Create Hub
              </button>
            )}
          </div>

          <CreateHubModal
            isOpen={showCreateModal}
            onClose={() => setShowCreateModal(false)}
            onCreated={handleHubCreated}
            token={token}
          />

          {loadingHubs ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : hubs.length === 0 ? (
            <EmptyState />
          ) : (
            <>
              <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-3">
                {hubs.map((hub) => (
                  <HubCard key={hub.id} hub={hub} />
                ))}
                {user.is_superuser && (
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
            </>
          )}
        </div>
      </main>

      <footer className="border-t border-[#C3C6D7] bg-white py-4">
        <div className="mx-auto flex max-w-[1280px] items-center justify-between px-6">
          <span className="text-xs text-[#737686]">
            &copy; 2024 Course Work. Your knowledge base, organized.
          </span>
        </div>
      </footer>
    </div>
  );
}

interface HubCardProps {
  readonly hub: HubPublic;
}

function HubCard({ hub }: HubCardProps) {
  return (
    <Link
      href={`/hubs/${hub.id}`}
      className="group flex h-full flex-col rounded-lg border border-border bg-white p-3.5 transition-all hover:border-primary hover:shadow-[0_4px_6px_-1px_rgba(0,0,0,0.1)]"
    >
      <div className="mb-3 flex h-9 w-9 items-center justify-center rounded-xl bg-primary/10">
        <Icon name="hub" className="text-primary text-xl" />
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
        <Icon name="chevron_right" className="text-primary -translate-x-1 opacity-0 transition-all group-hover:translate-x-0 group-hover:opacity-100" />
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
      <h2 className="text-lg font-semibold text-foreground">
        No hubs yet
      </h2>
      <p className="mt-1 text-[13px] text-secondary">
        Hubs will appear here once they are created by an administrator.
      </p>
    </div>
  );
}
