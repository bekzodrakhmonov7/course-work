"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { FormModal } from "@/components/ui/form-modal";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useResource } from "@/components/ui/use-resource";
import { useApiClient } from "@/components/shell";
import type { HubPublic, ModelPolicy, ProviderPublic } from "@/lib/api";
import { INSTALLATION_DEFAULT, POLICY_LABELS, keyOf, modelNameWhere, modelOf } from "@/lib/models";
import { activeUserOptions } from "@/lib/user-options";

interface CreateHubModalProps {
  onClose: () => void;
  /** The created hub and the id of the user named its hub administrator, who is its only member. */
  onCreated: (hub: HubPublic, hubAdministratorId: string) => void;
}

const POLICIES = (Object.keys(POLICY_LABELS) as ModelPolicy[]).map((value) => ({ value, label: POLICY_LABELS[value] }));

/**
 * The entries of the embedding models `policy` permits: the installation's default first, named, then each other
 * embedding model of a provider switched on, by name, on-premises only under "local only". More than one on-premises
 * embedding model may be registered (docs/adr/0027); the default is listed once.
 */
const embeddingEntries = (providers: ProviderPublic[], policy: ModelPolicy) => {
  const byName = providers
    .filter((p) => p.switched_on && (policy === "any_configured_provider" || p.location === "on_premises"))
    .flatMap((p) =>
      p.models
        .filter((m) => m.purpose === "embedding")
        .map((m) => ({ model: { provider: p.name, name: m.name }, location: p.location, isDefault: m.default }))
    );
  const onPremises = byName.filter((m) => m.location === "on_premises");
  const theDefault = onPremises.find((m) => m.isDefault) ?? onPremises[0];
  return [
    {
      value: INSTALLATION_DEFAULT,
      label: theDefault
        ? `The installation's default: ${modelNameWhere(theDefault.model, theDefault.location)}`
        : "The installation's default",
    },
    ...byName
      .filter((m) => m !== theDefault)
      .map((m) => ({ value: keyOf(m.model), label: modelNameWhere(m.model, m.location) })),
  ];
};

/**
 * Mount only while open; the fields reset by unmounting.
 *
 * The hub's model policy and embedding model are set here and never changed afterwards (FR-18, docs/adr/0017). "Local
 * only" is preselected; "any configured provider" is taken only once its warning is confirmed, and only then are the
 * registered embedding models offered.
 */
export function CreateHubModal({ onClose, onCreated }: CreateHubModalProps) {
  const api = useApiClient();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [hubAdministratorId, setHubAdministratorId] = useState("");
  const [policy, setPolicy] = useState<ModelPolicy>("local_only");
  const [confirmingAnyProvider, setConfirmingAnyProvider] = useState(false);
  const [embeddingModel, setEmbeddingModel] = useState(INSTALLATION_DEFAULT);
  const users = useResource((client) => client.users.list(), [], { fallback: "Failed to load users" });
  const providers = useResource((client) => client.providers.list(), [], { fallback: "Failed to load the providers" });

  function choosePolicy(chosen: ModelPolicy) {
    if (chosen === "any_configured_provider") {
      setConfirmingAnyProvider(true);
      return;
    }
    setPolicy("local_only");
    setEmbeddingModel(INSTALLATION_DEFAULT);
  }

  const embeddingChoices = embeddingEntries(providers.data ?? [], policy);

  async function submit() {
    const hub = await api.hubs.create({
      name: name.trim(),
      description: description.trim() || null,
      hub_administrator_id: hubAdministratorId,
      policy,
      ...(embeddingModel !== INSTALLATION_DEFAULT && { embedding_model: modelOf(embeddingModel) }),
    });
    onCreated(hub, hubAdministratorId);
  }

  return (
    <FormModal
      title="Create New Hub"
      isOpen
      onClose={onClose}
      onSubmit={submit}
      submitLabel="Create Hub"
      pendingLabel="Creating..."
      submitIcon="add"
      disabled={!name.trim() || !hubAdministratorId || confirmingAnyProvider}
      errorFallback="Failed to create hub"
    >
      <Input
        label="Hub Name"
        type="text"
        placeholder="e.g., Engineering Wiki"
        value={name}
        onChange={(e) => setName(e.target.value)}
        autoFocus
      />
      <Input
        label="Description (optional)"
        type="text"
        placeholder="What is this hub about?"
        value={description}
        onChange={(e) => setDescription(e.target.value)}
      />
      <Select
        label="Hub Administrator"
        placeholder={users.status === "loading" ? "Loading users..." : "Select a user"}
        options={activeUserOptions(users.data ?? [])}
        value={hubAdministratorId}
        onChange={(e) => setHubAdministratorId(e.target.value)}
        error={users.error?.message}
        hint="Becomes the hub's first member. You join the hub only if you choose yourself."
      />
      <Select
        label="Model policy"
        options={POLICIES}
        value={policy}
        disabled={confirmingAnyProvider}
        onChange={(e) => choosePolicy(e.target.value as ModelPolicy)}
        hint="Set now and never changed afterwards."
      />
      {confirmingAnyProvider && (
        <div role="alert" className="space-y-3 rounded-lg bg-danger-subtle px-3 py-2 text-sm text-fg-muted">
          <p>
            The hub&apos;s passages, its questions and the earlier exchanges of its chat sessions may be sent to the
            provider of each model it uses. Nobody can change the hub&apos;s model policy or its embedding model
            afterwards.
          </p>
          <div className="flex gap-2">
            <Button
              type="button"
              size="sm"
              onClick={() => {
                setPolicy("any_configured_provider");
                setConfirmingAnyProvider(false);
              }}
            >
              Allow any configured provider
            </Button>
            <Button type="button" variant="secondary" size="sm" onClick={() => setConfirmingAnyProvider(false)}>
              Keep local only
            </Button>
          </div>
        </div>
      )}
      {embeddingChoices.length > 1 ? (
        <Select
          label="Embedding model"
          options={embeddingChoices}
          value={embeddingModel}
          onChange={(e) => setEmbeddingModel(e.target.value)}
          error={providers.error?.message}
          hint="Turns the hub's text into searchable form; never changed afterwards."
        />
      ) : (
        <p className="text-sm text-fg-muted">
          The hub is indexed by the installation&apos;s default embedding model, on-premises.
        </p>
      )}
    </FormModal>
  );
}
