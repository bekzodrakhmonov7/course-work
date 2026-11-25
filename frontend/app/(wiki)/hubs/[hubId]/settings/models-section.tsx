"use client";

import { useEffect, useRef } from "react";
import { useActiveHub, useApiClient } from "@/components/shell";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Select } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { useResource } from "@/components/ui/use-resource";
import type { HubModels, HubModelsChange, ModelPolicy, RegisteredModel } from "@/lib/api";
import { INSTALLATION_DEFAULT, POLICY_LABELS, keyOf, modelName, modelNameWhere, modelOf } from "@/lib/models";
import { isArchived } from "@/lib/permissions";

/** Every policy, so the locked field shows what the hub was created with among what there is. */
const POLICIES = (Object.keys(POLICY_LABELS) as ModelPolicy[]).map((value) => ({ value, label: POLICY_LABELS[value] }));

const optionsFor = (models: RegisteredModel[]) =>
  models.map((m) => ({ value: keyOf(m), label: modelNameWhere(m, m.location) }));

/**
 * The hub's model policy and its answering and embedding models, for its hub administrators (FR-18). The policy and
 * the embedding model were set when the hub was created and are shown read only (docs/adr/0017); the answering model is
 * a choice among the models the server says the hub may choose, sent at once. Read-only in an archived hub.
 */
export function ModelsSection() {
  const api = useApiClient();
  const { hub, hubId } = useActiveHub();
  const models = useResource((client) => client.hubs.models(hubId), [hubId], {
    fallback: "Failed to load the hub's models",
  });
  const readOnly = isArchived(hub);

  // The hub is read again when it may have changed: its models follow it.
  const { reload } = models;
  const seenHub = useRef(hub);
  useEffect(() => {
    if (seenHub.current === hub) return;
    seenHub.current = hub;
    void reload();
  }, [hub, reload]);

  async function send(change: HubModelsChange) {
    const changed = await api.hubs.changeModels(hubId, change);
    models.setData(() => changed);
  }
  const sending = useAsyncAction(send, { fallback: "Failed to change the hub's models" });

  if (models.status === "loading") {
    return (
      <Frame>
        <Spinner className="h-6 w-6" />
      </Frame>
    );
  }
  if (models.status === "error") {
    return (
      <Frame>
        <ErrorBanner message={models.error.message} />
      </Frame>
    );
  }
  const current: HubModels = models.data;

  // The installation's default first, which the hub follows when it is changed; then each model by name, which stays.
  const answeringEntries = [
    { value: INSTALLATION_DEFAULT, label: `The installation's default (now ${current.default_answering_model.name})` },
    ...optionsFor(current.models),
  ];
  return (
    <Frame>
      <ErrorBanner message={sending.error} />
      {readOnly && <p className="text-sm text-fg-muted">The models are not changed while the hub is archived.</p>}
      <p className="text-sm text-fg-muted">
        The model policy and the embedding model were set when the hub was created, and nobody changes them.
      </p>
      <div className="grid gap-4 md:grid-cols-2">
        <Select label="Model policy" options={POLICIES} value={current.policy} disabled />
        <Select
          label="Answering model"
          options={answeringEntries}
          value={current.answering_model.installation_default ? INSTALLATION_DEFAULT : keyOf(current.answering_model)}
          disabled={readOnly || sending.pending}
          onChange={(e) =>
            void sending.run({
              answering_model: e.target.value === INSTALLATION_DEFAULT ? INSTALLATION_DEFAULT : modelOf(e.target.value),
            })
          }
        />
        <Select
          label="Embedding model"
          options={[{ value: keyOf(current.embedding_model), label: modelName(current.embedding_model) }]}
          value={keyOf(current.embedding_model)}
          disabled
        />
      </div>
    </Frame>
  );
}

function Frame({ children }: { children: React.ReactNode }) {
  return (
    <section className="space-y-4 rounded-lg border border-line bg-white p-5">
      <div>
        <h2 className="text-xl font-semibold text-fg">Models</h2>
        <p className="mt-1 text-sm text-fg-muted">
          Which models answer the hub&apos;s questions and scan its text, and turn it into searchable form.
        </p>
      </div>
      {children}
    </section>
  );
}
