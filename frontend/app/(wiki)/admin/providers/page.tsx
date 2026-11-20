"use client";

import { useState } from "react";
import { useApi, useAuth } from "@/components/auth-provider";
import { useRequireAccess, WikiTopbar } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { FormModal } from "@/components/ui/form-modal";
import { Spinner } from "@/components/ui/spinner";
import { Table, Tbody, Td, Th, Thead, Tr } from "@/components/ui/table";
import { useResource } from "@/components/ui/use-resource";
import type { ProviderPublic } from "@/lib/api";
import { howMany } from "@/lib/deleted-pages";
import { canSeeAdminArea } from "@/lib/permissions";

/**
 * The providers registered in the installation's configuration, for system administrators: each with its location,
 * its models and whether it is switched on, and how many hubs answer by it, scan by it and are indexed by it.
 * Counts only, nothing of a hub (ADR-0008); no key and no path. A cloud provider is switched off, after its counts
 * are shown and confirmed, and on again; the on-premises provider stays on.
 */
export default function ProvidersPage() {
  const { user } = useAuth();
  const allowed = useRequireAccess(canSeeAdminArea(user), "/dashboard");
  // Load nothing while the redirect is pending; a denied caller would only get a 403.
  const providersRes = useResource((api) => api.providers.list(), [], {
    fallback: "Failed to load the providers",
    enabled: allowed,
  });
  const [switchingOff, setSwitchingOff] = useState<ProviderPublic | null>(null);
  const [switchingOn, setSwitchingOn] = useState<ProviderPublic | null>(null);

  if (!allowed) return null;

  return (
    <>
      <WikiTopbar
        breadcrumbs={[
          { label: "Home", href: "/dashboard" },
          { label: "Admin", href: "/admin/users" },
          { label: "Providers" },
        ]}
      />
      <main className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto max-w-6xl">
          <div className="mb-6">
            <h1 className="text-2xl font-semibold text-[#0B1C30]">Providers</h1>
            <p className="mt-1 text-[13px] text-[#737686]">
              Providers, their models and their access keys are registered in the installation&apos;s configuration.
              A cloud provider switched off is used by no hub from the next request; the on-premises provider stays
              on.
            </p>
          </div>

          {providersRes.status === "loading" ? (
            <div className="flex justify-center py-12">
              <Spinner className="h-8 w-8" />
            </div>
          ) : providersRes.status === "error" ? (
            <ErrorBanner message={providersRes.error.message} />
          ) : (
            <Table>
              <Thead>
                <Tr>
                  <Th>Provider</Th>
                  <Th>Location</Th>
                  <Th>Models</Th>
                  <Th>Hubs answering by it</Th>
                  <Th>Hubs scanning by it</Th>
                  <Th>Hubs indexed by it</Th>
                  <Th>Switched on</Th>
                </Tr>
              </Thead>
              <Tbody>
                {providersRes.data.map((provider) => (
                  <Tr key={provider.name}>
                    <Td>
                      <span className="text-sm font-medium text-[#0B1C30]">{provider.name}</span>
                    </Td>
                    <Td className="text-[#434655]">{provider.location === "cloud" ? "Cloud" : "On-premises"}</Td>
                    <Td className="text-[13px] text-[#434655]">
                      <ul>
                        {provider.models.map((model) => (
                          <li key={`${model.purpose}/${model.name}`}>{`${model.name} (${model.purpose})`}</li>
                        ))}
                      </ul>
                    </Td>
                    <Td aria-label="Hubs answering by it" className="text-[#434655]">
                      {provider.hubs.answering}
                    </Td>
                    <Td aria-label="Hubs scanning by it" className="text-[#434655]">
                      {provider.hubs.scan}
                    </Td>
                    <Td aria-label="Hubs indexed by it" className="text-[#434655]">
                      {provider.hubs.embedding}
                    </Td>
                    <Td>
                      <div className="flex flex-wrap items-center gap-3">
                        {provider.switched_on ? (
                          <span className="inline-flex items-center rounded-full bg-[#DBE1FF] px-2.5 py-0.5 text-[12px] font-semibold text-[#2563EB]">
                            Switched on
                          </span>
                        ) : (
                          <span className="inline-flex items-center rounded-full bg-[#FFDAD6] px-2.5 py-0.5 text-[12px] font-semibold text-[#BA1A1A]">
                            Switched off
                          </span>
                        )}
                        {provider.location === "cloud" &&
                          (provider.switched_on ? (
                            <Button variant="secondary" size="sm" onClick={() => setSwitchingOff(provider)}>
                              Switch off
                            </Button>
                          ) : (
                            <Button variant="secondary" size="sm" onClick={() => setSwitchingOn(provider)}>
                              Switch on
                            </Button>
                          ))}
                      </div>
                    </Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          )}
        </div>
      </main>

      {switchingOff && (
        <SwitchOffModal
          provider={switchingOff}
          onClose={() => setSwitchingOff(null)}
          onSettled={() => void providersRes.reload()}
        />
      )}
      {switchingOn && (
        <SwitchOnModal
          provider={switchingOn}
          onClose={() => setSwitchingOn(null)}
          onSettled={() => void providersRes.reload()}
        />
      )}
    </>
  );
}

/** What switching the provider off would do, in the three counts, sent only once confirmed. */
function SwitchOffModal({
  provider,
  onClose,
  onSettled,
}: {
  provider: ProviderPublic;
  onClose: () => void;
  onSettled: () => void;
}) {
  const api = useApi();
  const countsRes = useResource((client) => client.providers.switchingOff(provider.name), [provider.name], {
    fallback: "Failed to load what switching off would do",
  });

  async function handleSubmit() {
    if (!api) return;
    try {
      await api.providers.switchOff(provider.name);
    } finally {
      onSettled();
    }
  }

  const counts = countsRes.data;
  return (
    <FormModal
      title={`Switch off ${provider.name}`}
      isOpen
      onClose={onClose}
      onSubmit={handleSubmit}
      submitLabel="Switch off"
      pendingLabel="Switching off..."
      disabled={!counts}
      errorFallback="Failed to switch the provider off"
    >
      <ErrorBanner message={countsRes.error?.message ?? ""} />
      {counts ? (
        <div className="space-y-2 text-sm text-[#434655]">
          <p>From the next request no hub uses {provider.name}, and hub administrators cannot choose its models.</p>
          <ul className="list-disc space-y-1 pl-5">
            <li>
              {`${howMany(counts.answering, "hub")} ${counts.answering === 1 ? "answers" : "answer"} by it`}: it gets
              the installation&apos;s default answering model.
            </li>
            <li>
              {`${howMany(counts.scan, "hub")} ${counts.scan === 1 ? "scans" : "scan"} by it`}: its scan is made by
              the installation&apos;s default answering model.
            </li>
            <li>
              {`${howMany(counts.embedding, "hub")} ${counts.embedding === 1 ? "is" : "are"} indexed by it`}: it gets
              the installation&apos;s default embedding model, is under maintenance and takes no question until its
              passages are rebuilt by the default embedding model.
            </li>
          </ul>
        </div>
      ) : (
        countsRes.status === "loading" && (
          <div className="flex justify-center py-4">
            <Spinner className="h-6 w-6" />
          </div>
        )
      )}
    </FormModal>
  );
}

function SwitchOnModal({
  provider,
  onClose,
  onSettled,
}: {
  provider: ProviderPublic;
  onClose: () => void;
  onSettled: () => void;
}) {
  const api = useApi();

  async function handleSubmit() {
    if (!api) return;
    try {
      await api.providers.switchOn(provider.name);
    } finally {
      onSettled();
    }
  }

  return (
    <FormModal
      title={`Switch on ${provider.name}`}
      isOpen
      onClose={onClose}
      onSubmit={handleSubmit}
      submitLabel="Switch on"
      pendingLabel="Switching on..."
      errorFallback="Failed to switch the provider on"
    >
      <p className="text-sm text-[#434655]">
        No hub changes: hub administrators may choose its models again, and a hub uses them only once its hub
        administrator chooses them.
      </p>
    </FormModal>
  );
}
