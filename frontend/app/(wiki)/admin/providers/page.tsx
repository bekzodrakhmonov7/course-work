"use client";

import { useState } from "react";
import { useApi } from "@/components/auth-provider";
import { AdminScreenFrame } from "@/components/shell";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { FormModal } from "@/components/ui/form-modal";
import { Spinner } from "@/components/ui/spinner";
import { Table, Tbody, Td, Th, Thead, Tr } from "@/components/ui/table";
import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import type { ProviderPublic } from "@/lib/api";
import { howMany } from "@/lib/deleted-pages";

/**
 * The registry of providers, kept in the database (ADR-0027), read-only for system administrators: each provider with
 * its kind, address, location, whether it has an access key (never the key), its models, whether it is switched on,
 * and how many hubs answer by it and how many are indexed by it. Counts only, nothing of a hub (ADR-0008). With no
 * model registered it says that no question can be answered. A cloud provider is switched off, after its counts are
 * shown and confirmed, and on again; the on-premises provider stays on.
 */
export default function ProvidersPage() {
  const providersRes = useResource((api) => api.providers.list(), [], {
    fallback: "Failed to load the providers",
  });
  const [switchingOff, setSwitchingOff] = useState<ProviderPublic | null>(null);
  const [switchingOn, setSwitchingOn] = useState<ProviderPublic | null>(null);

  return (
    <>
      <AdminScreenFrame
        segment="providers"
        intro="The providers the wiki may use and their models. A cloud provider switched off is used by no hub from the next request; the on-premises provider stays on."
      >
        <Loaded resource={providersRes}>
          {(providers) =>
            noModelRegistered(providers) ? (
              <ErrorBanner message="No model is registered, so no question can be answered. Register the providers and their models." />
            ) : (
            <Table>
              <Thead>
                <Tr>
                  <Th>Provider</Th>
                  <Th>Kind</Th>
                  <Th>Address</Th>
                  <Th>Location</Th>
                  <Th>Access key</Th>
                  <Th>Models</Th>
                  <Th>Hubs answering by it</Th>
                  <Th>Hubs indexed by it</Th>
                  <Th>Switched on</Th>
                </Tr>
              </Thead>
              <Tbody>
                {providers.map((provider) => (
                  <Tr key={provider.name}>
                    <Td>
                      <span className="text-sm font-medium text-fg">{provider.name}</span>
                    </Td>
                    <Td className="text-fg-muted">{provider.kind}</Td>
                    <Td className="text-sm text-fg-muted">{provider.address ?? "The kind's usual address"}</Td>
                    <Td className="text-fg-muted">{provider.location === "cloud" ? "Cloud" : "On-premises"}</Td>
                    <Td className="text-fg-muted">{provider.access_key_set ? "Access key set" : "No access key"}</Td>
                    <Td className="text-sm text-fg-muted">
                      <ul>
                        {provider.models.map((model) => (
                          <li key={`${model.purpose}/${model.name}`}>{described(model)}</li>
                        ))}
                      </ul>
                    </Td>
                    <Td aria-label="Hubs answering by it" className="text-fg-muted">
                      {provider.hubs.answering}
                    </Td>
                    <Td aria-label="Hubs indexed by it" className="text-fg-muted">
                      {provider.hubs.embedding}
                    </Td>
                    <Td>
                      <div className="flex flex-wrap items-center gap-3">
                        {provider.switched_on ? (
                          <span className="inline-flex items-center rounded-sm bg-accent-subtle px-1.5 py-0.5 text-xs font-medium text-accent">
                            Switched on
                          </span>
                        ) : (
                          <span className="inline-flex items-center rounded-sm bg-danger-subtle px-1.5 py-0.5 text-xs font-medium text-danger">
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
            )
          }
        </Loaded>
      </AdminScreenFrame>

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

type RegisteredModel = ProviderPublic["models"][number];

/** No question is answered without a default answering and a default embedding model. */
function noModelRegistered(providers: ProviderPublic[]): boolean {
  const defaults = new Set(providers.flatMap((p) => p.models.filter((m) => m.default).map((m) => m.purpose)));
  return !defaults.has("answering") || !defaults.has("embedding");
}

/** A model with its purpose and what is registered of it: "bge-m3 (embedding, default, 1024 dimensions)". */
function described(model: RegisteredModel): string {
  const installations = model.purpose === "reranking" || model.purpose === "verification";
  const marks = [
    model.purpose,
    model.default && !installations && "default",
    model.dimensions != null && `${model.dimensions} dimensions`,
    model.limit != null && `limit ${model.limit}`,
    model.takes_no_temperature && "takes no temperature",
    model.no_thinking && "no thinking",
  ].filter(Boolean);
  return `${model.name} (${marks.join(", ")})`;
}

/** What switching the provider off would do, in the two counts, sent only once confirmed. */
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
        <div className="space-y-2 text-sm text-fg-muted">
          <p>
            Once you confirm, nothing more is sent to {provider.name}, not even by indexing already under way, and hub
            administrators cannot choose its models.
          </p>
          <ul className="list-disc space-y-1 pl-5">
            <li>
              {`${howMany(counts.answering, "hub")} ${counts.answering === 1 ? "answers" : "answer"} by it`}: it gets
              the installation&apos;s default answering model.
            </li>
            <li>
              {`${howMany(counts.embedding, "hub")} ${counts.embedding === 1 ? "is" : "are"} indexed by it`}: it keeps
              its embedding model and takes no question while the provider is off, and takes them again on its own once
              it is switched on.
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
      <p className="text-sm text-fg-muted">
        No hub&apos;s answering model changes: hub administrators may choose its models again, and a hub answers by
        them only once its hub administrator chooses them. Hubs indexed by it take questions again on their own.
      </p>
    </FormModal>
  );
}
