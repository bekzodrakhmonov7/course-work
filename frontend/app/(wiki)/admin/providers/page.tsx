"use client";

import { useState, type FormEvent } from "react";
import { useApi } from "@/components/auth-provider";
import { AdminScreenFrame } from "@/components/shell";
import { useApiClient } from "@/components/shell/use-api-client";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { ErrorBanner } from "@/components/ui/error-banner";
import { FormModal } from "@/components/ui/form-modal";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { Spinner } from "@/components/ui/spinner";
import { Table, Tbody, Td, Th, Thead, Tr } from "@/components/ui/table";
import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import type { ModelRegistration, ProviderPublic } from "@/lib/api";
import { howMany } from "@/lib/deleted-pages";

/**
 * The registry of providers, kept in the database (ADR-0027), read-only for system administrators: each provider with
 * its kind, address, location, whether it has an access key (never the key), its models, whether it is switched on,
 * and how many hubs answer by it and how many are indexed by it. Counts only, nothing of a hub (ADR-0008). With no
 * model registered it says that no question can be answered. A cloud provider is switched off, after its counts are
 * shown and confirmed, and on again; the on-premises provider stays on.
 *
 * A provider is registered here, then changed only in its address and access key, and removed; a model is added to it
 * and removed. The server keeps the rules and says why it refuses; the page shows its sentence. The providers of the
 * reranking and checking models are the operator's and are not changed here.
 */
export default function ProvidersPage() {
  const providersRes = useResource((api) => api.providers.list(), [], {
    fallback: "Failed to load the providers",
  });
  const [switchingOff, setSwitchingOff] = useState<ProviderPublic | null>(null);
  const [switchingOn, setSwitchingOn] = useState<ProviderPublic | null>(null);
  const [registering, setRegistering] = useState(false);
  const [changing, setChanging] = useState<ProviderPublic | null>(null);
  const [addingTo, setAddingTo] = useState<ProviderPublic | null>(null);
  const [removing, setRemoving] = useState<Removal | null>(null);
  const [warning, setWarning] = useState("");
  const reload = () => void providersRes.reload();

  return (
    <>
      <AdminScreenFrame
        segment="providers"
        intro="The providers the wiki may use and their models. A cloud provider switched off is used by no hub from the next request; the on-premises provider stays on."
      >
        <div className="mb-4 flex justify-end">
          <Button onClick={() => setRegistering(true)}>Register a provider</Button>
        </div>
        {warning && (
          <p role="status" className="mb-4 rounded-md bg-warning-subtle px-3 py-2 text-sm text-fg">
            {warning}
          </p>
        )}
        <Loaded resource={providersRes}>
          {(providers) => (
            <>
            {noModelRegistered(providers) && (
              <ErrorBanner message="No model is registered, so no question can be answered. Register the providers and their models." />
            )}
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
                  <Th>Registry</Th>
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
                          <li key={`${model.purpose}/${model.name}`} className="flex items-center gap-2">
                            <span>{described(model)}</span>
                            {!isInstallations(provider) && (
                              <Button
                                variant="secondary"
                                size="sm"
                                aria-label={`Remove ${model.name}`}
                                onClick={() => setRemoving({ provider, model })}
                              >
                                Remove
                              </Button>
                            )}
                          </li>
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
                    <Td>
                      {!isInstallations(provider) && (
                        <div className="flex flex-wrap items-center gap-2">
                          <Button variant="secondary" size="sm" onClick={() => setChanging(provider)}>
                            Change
                          </Button>
                          <Button variant="secondary" size="sm" onClick={() => setAddingTo(provider)}>
                            Add a model
                          </Button>
                          <Button variant="secondary" size="sm" onClick={() => setRemoving({ provider })}>
                            Remove the provider
                          </Button>
                        </div>
                      )}
                    </Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
            </>
          )}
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
      {registering && <RegisterModal onClose={() => setRegistering(false)} onSettled={reload} />}
      {changing && <ChangeModal provider={changing} onClose={() => setChanging(null)} onSettled={reload} />}
      {addingTo && (
        <AddModelModal
          provider={addingTo}
          onClose={() => setAddingTo(null)}
          onSaved={(saved) => {
            setWarning(saved ?? "");
            reload();
          }}
        />
      )}
      {removing && <RemoveModal removal={removing} onClose={() => setRemoving(null)} onSettled={reload} />}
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

/** A provider to remove, or one of its models. */
type Removal = { provider: ProviderPublic; model?: RegisteredModel };

const KINDS = ["ollama", "openai", "anthropic", "google", "tei"];
const PURPOSES: ModelRegistration["purpose"][] = ["answering", "embedding", "reranking", "verification"];

/** The provider of the reranking or the checking model, the operator's: not changed on this page. */
function isInstallations(provider: ProviderPublic): boolean {
  return provider.models.some((m) => m.purpose === "reranking" || m.purpose === "verification");
}

function RegisterModal({ onClose, onSettled }: { onClose: () => void; onSettled: () => void }) {
  const api = useApi();
  const [name, setName] = useState("");
  const [kind, setKind] = useState("ollama");
  const [address, setAddress] = useState("");
  const [location, setLocation] = useState<ProviderPublic["location"]>("on_premises");
  const [accessKey, setAccessKey] = useState("");

  async function handleSubmit() {
    if (!api) return;
    await api.providers.register({
      name: name.trim(),
      kind,
      address: address.trim() || null,
      location,
      access_key: accessKey || null,
    });
    onSettled();
  }

  return (
    <FormModal
      title="Register a provider"
      isOpen
      onClose={onClose}
      onSubmit={handleSubmit}
      submitLabel="Register"
      pendingLabel="Registering..."
      disabled={!name.trim()}
      errorFallback="Failed to register the provider"
    >
      <Input label="Name" value={name} onChange={(e) => setName(e.target.value)} />
      <Select
        label="Kind"
        options={KINDS.map((k) => ({ value: k, label: k }))}
        value={kind}
        onChange={(e) => setKind(e.target.value)}
      />
      <Input label="Address" value={address} onChange={(e) => setAddress(e.target.value)} />
      <Select
        label="Location"
        options={[
          { value: "on_premises", label: "On-premises" },
          { value: "cloud", label: "Cloud" },
        ]}
        value={location}
        onChange={(e) => setLocation(e.target.value as ProviderPublic["location"])}
      />
      <Input
        label="Access key"
        type="password"
        autoComplete="off"
        value={accessKey}
        onChange={(e) => setAccessKey(e.target.value)}
      />
      <p className="text-sm text-fg-muted">
        Its kind and location never change once it is registered. Registering a cloud provider states that the
        organisation may send it text; only hubs whose model policy allows any configured provider use it.
      </p>
    </FormModal>
  );
}

function ChangeModal({
  provider,
  onClose,
  onSettled,
}: {
  provider: ProviderPublic;
  onClose: () => void;
  onSettled: () => void;
}) {
  const api = useApi();
  const [address, setAddress] = useState(provider.address ?? "");
  const [accessKey, setAccessKey] = useState("");
  const [removeKey, setRemoveKey] = useState(false);

  async function handleSubmit() {
    if (!api) return;
    await api.providers.change(provider.name, {
      address: address.trim() || null,
      ...(removeKey ? { access_key: null } : accessKey ? { access_key: accessKey } : {}),
    });
    onSettled();
  }

  return (
    <FormModal
      title={`Change ${provider.name}`}
      isOpen
      onClose={onClose}
      onSubmit={handleSubmit}
      submitLabel="Save"
      pendingLabel="Saving..."
      errorFallback="Failed to change the provider"
    >
      <Input label="Address" value={address} onChange={(e) => setAddress(e.target.value)} />
      <Input
        label="Access key"
        type="password"
        autoComplete="off"
        value={accessKey}
        disabled={removeKey}
        hint={provider.access_key_set ? "An access key is set: type a new one to replace it." : "No access key is set."}
        onChange={(e) => setAccessKey(e.target.value)}
      />
      {provider.access_key_set && (
        <Checkbox label="Remove the access key" checked={removeKey} onChange={(e) => setRemoveKey(e.target.checked)} />
      )}
    </FormModal>
  );
}

function AddModelModal({
  provider,
  onClose,
  onSaved,
}: {
  provider: ProviderPublic;
  onClose: () => void;
  onSaved: (warning: string | null) => void;
}) {
  const api = useApi();
  const [name, setName] = useState("");
  const [purpose, setPurpose] = useState<ModelRegistration["purpose"]>("answering");
  const [dimensions, setDimensions] = useState("");
  const [takesNoTemperature, setTakesNoTemperature] = useState(false);
  const [noThinking, setNoThinking] = useState(false);

  async function handleSubmit() {
    if (!api) return;
    const saved = await api.providers.addModel(provider.name, {
      name: name.trim(),
      purpose,
      dimensions: purpose === "embedding" && dimensions ? Number(dimensions) : null,
      takes_no_temperature: purpose === "answering" && takesNoTemperature,
      no_thinking: purpose === "answering" && noThinking,
    });
    onSaved(saved.warning);
  }

  return (
    <FormModal
      title={`Add a model to ${provider.name}`}
      isOpen
      onClose={onClose}
      onSubmit={handleSubmit}
      submitLabel="Add"
      pendingLabel="Adding..."
      disabled={!name.trim()}
      errorFallback="Failed to add the model"
    >
      <Input label="Model name" value={name} onChange={(e) => setName(e.target.value)} />
      <Select
        label="Purpose"
        options={PURPOSES.map((p) => ({ value: p, label: p }))}
        value={purpose}
        onChange={(e) => setPurpose(e.target.value as ModelRegistration["purpose"])}
      />
      {purpose === "embedding" && (
        <Input
          label="Dimensions"
          type="number"
          min={1}
          value={dimensions}
          onChange={(e) => setDimensions(e.target.value)}
        />
      )}
      {purpose === "answering" && (
        <>
          <Checkbox
            label="Takes no temperature"
            checked={takesNoTemperature}
            onChange={(e) => setTakesNoTemperature(e.target.checked)}
          />
          <Checkbox label="No thinking" checked={noThinking} onChange={(e) => setNoThinking(e.target.checked)} />
        </>
      )}
      <p className="text-sm text-fg-muted">
        The model is not fetched onto the provider: the wiki asks the provider whether it serves it, and warns if not.
      </p>
    </FormModal>
  );
}

function RemoveModal({
  removal,
  onClose,
  onSettled,
}: {
  removal: Removal;
  onClose: () => void;
  onSettled: () => void;
}) {
  const api = useApi();
  const { provider, model } = removal;

  async function handleSubmit() {
    if (!api) return;
    if (model) await api.providers.removeModel(provider.name, model.name, model.purpose);
    else await api.providers.remove(provider.name);
    onSettled();
  }

  return (
    <FormModal
      title={model ? `Remove ${model.name}` : `Remove ${provider.name}`}
      isOpen
      onClose={onClose}
      onSubmit={handleSubmit}
      submitLabel="Remove"
      pendingLabel="Removing..."
      errorFallback="Failed to remove"
    >
      <p className="text-sm text-fg-muted">
        {model
          ? `The ${model.purpose} model ${model.name} of ${provider.name} is removed from the registry.`
          : `${provider.name} is removed from the registry with its models.`}{" "}
        Nothing a hub uses is removed, archived hubs included.
      </p>
    </FormModal>
  );
}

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
