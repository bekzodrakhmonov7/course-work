"use client";

import { useState, type FormEvent } from "react";
import { useApi } from "@/components/auth-provider";
import { AdminScreenFrame } from "@/components/shell";
import { useApiClient } from "@/components/shell/use-api-client";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { FormModal } from "@/components/ui/form-modal";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useAsyncAction } from "@/components/ui/use-async-action";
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
        {providersRes.data && providersRes.data.length > 0 && (
          <DefaultsAndLimits providers={providersRes.data} onSaved={() => void providersRes.reload()} />
        )}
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

type DefaultPurpose = "answering" | "embedding";
type LimitName = "relevance" | "checking";

const HINTS: Record<DefaultPurpose, string> = {
  answering:
    "Hubs that follow the default answer by it from their next question; a hub whose administrator chose a model by name keeps it.",
  embedding:
    "Hubs created from now on start with it; every existing hub keeps its own, and nothing is rebuilt.",
};

/**
 * The installation's default answering and embedding models, each among the on-premises models of its purpose, and
 * the relevance and checking limits, from 0 to 1. The reranking and checking models are otherwise the operator's:
 * their name and address are shown in the table, read-only.
 */
function DefaultsAndLimits({ providers, onSaved }: { providers: ProviderPublic[]; onSaved: () => void }) {
  const limitOf = (purpose: RegisteredModel["purpose"]) =>
    providers.flatMap((p) => p.models).find((m) => m.purpose === purpose && m.default)?.limit ?? null;
  const relevance = limitOf("reranking");
  const checking = limitOf("verification");
  return (
    <section className="mt-6 space-y-4">
      <h2 className="text-base font-semibold text-fg">Defaults and limits</h2>
      <div className="grid max-w-3xl gap-4 sm:grid-cols-2">
        <DefaultForm purpose="answering" providers={providers} onSaved={onSaved} />
        <DefaultForm purpose="embedding" providers={providers} onSaved={onSaved} />
        {relevance !== null && <LimitForm which="relevance" limit={relevance} onSaved={onSaved} />}
        {checking !== null && <LimitForm which="checking" limit={checking} onSaved={onSaved} />}
      </div>
      <p className="text-sm text-fg-muted">
        The reranking and checking models are the operator&apos;s: their name and address are set where they are
        deployed. Only their limits are set here, from the numbers the measurement prints.
      </p>
    </section>
  );
}

function DefaultForm({
  purpose,
  providers,
  onSaved,
}: {
  purpose: DefaultPurpose;
  providers: ProviderPublic[];
  onSaved: () => void;
}) {
  const api = useApiClient();
  const choices = providers
    .filter((p) => p.location === "on_premises")
    .flatMap((p) => p.models.filter((m) => m.purpose === purpose).map((m) => ({ provider: p.name, model: m })));
  const current = choices.find((c) => c.model.default);
  const [chosen, setChosen] = useState(current ? `${current.provider}/${current.model.name}` : "");
  const save = useAsyncAction(
    async () => {
      const choice = choices.find((c) => `${c.provider}/${c.model.name}` === chosen);
      if (!choice) throw new Error(`Choose the default ${purpose} model.`);
      await api.providers.nameDefault(purpose, { provider: choice.provider, name: choice.model.name });
      onSaved();
    },
    { fallback: `Failed to name the default ${purpose} model` }
  );
  const label = `Default ${purpose} model`;

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void save.run();
  }

  return (
    <form
      aria-label={`Name the default ${purpose} model`}
      onSubmit={onSubmit}
      noValidate
      className="space-y-3 rounded-lg border border-line bg-white p-4"
    >
      <ErrorBanner message={save.error} />
      <Select
        label={label}
        value={chosen}
        onChange={(e) => setChosen(e.target.value)}
        placeholder={choices.length === 0 ? `No on-premises ${purpose} model is registered` : undefined}
        options={choices.map((c) => ({ value: `${c.provider}/${c.model.name}`, label: `${c.model.name} (${c.provider})` }))}
        hint={HINTS[purpose]}
      />
      <Button type="submit" size="sm" disabled={save.pending || choices.length === 0}>
        Save
      </Button>
    </form>
  );
}

function LimitForm({ which, limit, onSaved }: { which: LimitName; limit: number; onSaved: () => void }) {
  const api = useApiClient();
  const [typed, setTyped] = useState(String(limit));
  const save = useAsyncAction(
    async () => {
      const value = typed.trim() === "" ? NaN : Number(typed);
      if (!(Number.isFinite(value) && value >= 0 && value <= 1)) {
        throw new Error(`Enter a number from 0 to 1 for the ${which} limit.`);
      }
      await api.providers.setLimit(which, value);
      onSaved();
    },
    { fallback: `Failed to set the ${which} limit` }
  );

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    void save.run();
  }

  return (
    <form
      aria-label={`Set the ${which} limit`}
      onSubmit={onSubmit}
      noValidate
      className="space-y-3 rounded-lg border border-line bg-white p-4"
    >
      <ErrorBanner message={save.error} />
      <Input
        label={which === "relevance" ? "Relevance limit" : "Checking limit"}
        type="number"
        min={0}
        max={1}
        step="any"
        value={typed}
        onChange={(e) => setTyped(e.target.value)}
        hint={
          which === "relevance"
            ? "From 0 to 1. Holds from the next first question of a chat session."
            : "From 0 to 1. Holds from the next answer checked."
        }
      />
      <Button type="submit" size="sm" disabled={save.pending}>
        Save
      </Button>
    </form>
  );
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
