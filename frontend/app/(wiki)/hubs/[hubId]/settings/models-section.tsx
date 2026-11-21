"use client";

import { useEffect, useRef } from "react";
import { POLICY_LABELS } from "@/components/create-hub-modal";
import { useActiveHub, useApiClient } from "@/components/shell";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { useResource } from "@/components/ui/use-resource";
import type { HubModels, HubModelsChange, ModelChoice, RegisteredModel } from "@/lib/api";
import { isArchived } from "@/lib/permissions";

// A model as a select's value: its provider's name and its own, either of which may hold any character.
const keyOf = (model: ModelChoice): string => JSON.stringify([model.provider, model.name]);
const modelOf = (key: string): ModelChoice => {
  const [provider, name] = JSON.parse(key) as [string, string];
  return { provider, name };
};
// The entry of the installation's default, a value no model's key takes.
const INSTALLATION_DEFAULT = "installation_default";
const optionsFor = (models: RegisteredModel[]) =>
  models.map((m) => ({
    value: keyOf(m),
    label: `${m.name} (${m.provider}, ${m.location === "on_premises" ? "on-premises" : "cloud"})`,
  }));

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

  // The hub is read again while it is under maintenance: the progress follows it.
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
      {current.maintenance && (
        <p role="status" className="rounded-lg bg-[#DBE1FF] px-3 py-2 text-[13px] text-[#434655]">
          The hub is under maintenance: {current.maintenance.rebuilt} of{" "}
          {current.maintenance.rebuilt + current.maintenance.left} current versions rebuilt so far by its embedding
          model. It takes no question until the rebuild is complete, and then takes them again on its own.
        </p>
      )}
      {readOnly && <p className="text-[13px] text-[#737686]">The models are not changed while the hub is archived.</p>}
      <p className="text-[13px] text-[#737686]">
        The model policy and the embedding model were set when the hub was created, and nobody changes them.
      </p>
      <div className="grid gap-4 md:grid-cols-2">
        <Input label="Model policy" value={POLICY_LABELS[current.policy]} readOnly />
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
        <Input label="Embedding model" value={`${current.embedding_model.name} (${current.embedding_model.provider})`} readOnly />
      </div>
    </Frame>
  );
}

function Frame({ children }: { children: React.ReactNode }) {
  return (
    <section className="space-y-4 rounded-lg border border-[#C3C6D7] bg-white p-5">
      <div>
        <h2 className="text-xl font-semibold text-[#0B1C30]">Models</h2>
        <p className="mt-1 text-[13px] text-[#737686]">
          Which models answer the hub&apos;s questions and scan its text, and turn it into searchable form.
        </p>
      </div>
      {children}
    </section>
  );
}
