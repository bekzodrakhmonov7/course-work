"use client";

import { useEffect, useRef, useState } from "react";
import { useActiveHub, useApiClient } from "@/components/shell";
import { ErrorBanner } from "@/components/ui/error-banner";
import { FormModal } from "@/components/ui/form-modal";
import { Select } from "@/components/ui/select";
import { Spinner } from "@/components/ui/spinner";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { useResource } from "@/components/ui/use-resource";
import type { HubModels, HubModelsChange, ModelChoice, ModelPolicy, RegisteredModel, ReplacedModel } from "@/lib/api";
import { isArchived } from "@/lib/permissions";

const POLICIES: { value: ModelPolicy; label: string }[] = [
  { value: "local_only", label: "Local only" },
  { value: "any_configured_provider", label: "Any configured provider" },
];

/** A change that waits for the hub administrator's confirmation, with what it costs. */
interface Confirming {
  title: string;
  warning: string;
  change: HubModelsChange;
}

// A model as a select's value: its provider's name and its own, either of which may hold any character.
const keyOf = (model: ModelChoice): string => JSON.stringify([model.provider, model.name]);
const modelOf = (key: string): ModelChoice => {
  const [provider, name] = JSON.parse(key) as [string, string];
  return { provider, name };
};
// The entry of the installation's default, a value no model's key takes.
const INSTALLATION_DEFAULT = "installation_default";
const sameModel = (a: ModelChoice, b: ModelChoice) => a.provider === b.provider && a.name === b.name;
const optionsFor = (models: RegisteredModel[], purpose: RegisteredModel["purpose"]) =>
  models
    .filter((m) => m.purpose === purpose)
    .map((m) => ({
      value: keyOf(m),
      label: `${m.name} (${m.provider}, ${m.location === "on_premises" ? "on-premises" : "cloud"})`,
    }));
/** The mark of a model replaced because its provider was switched off, until the settings are changed. */
const replacedMark = (replaced: ReplacedModel[], use: ReplacedModel["use"]): string | undefined => {
  const model = replaced.find((r) => r.use === use);
  return model && `Replaced: "${model.name}" of provider "${model.provider}", whose provider was switched off.`;
};

/**
 * The hub's model policy and its answering, embedding and scan's models, for its hub administrators (FR-18): each a
 * choice among the models the server says the hub may choose. A change of the policy or of the embedding model is sent
 * only once its warning is confirmed; the others at once. Read-only in an archived hub.
 */
export function ModelsSection() {
  const api = useApiClient();
  const { hub, hubId, refreshHub } = useActiveHub();
  const models = useResource((client) => client.hubs.models(hubId), [hubId], {
    fallback: "Failed to load the hub's models",
  });
  const [confirming, setConfirming] = useState<Confirming | null>(null);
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
    // Members are shown the maintenance by the hub, read again when this change began one.
    if ((changed.maintenance !== null) !== hub.under_maintenance) await refreshHub();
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
  const embeddingIsCloud = current.models.some(
    (m) => m.location === "cloud" && m.purpose === "embedding" && sameModel(m, current.embedding_model)
  );

  function choosePolicy(policy: ModelPolicy) {
    setConfirming({
      title: "Change the model policy",
      warning:
        policy === "any_configured_provider"
          ? "The hub's passages, its questions and the earlier exchanges of its chat sessions may then be sent to the provider of each model you choose."
          : `Every model of the hub whose provider is not on-premises becomes the installation's default.${
              embeddingIsCloud
                ? " The hub takes no question until its passages are rebuilt by the default embedding model."
                : ""
            }`,
      change: { policy },
    });
  }

  function chooseEmbeddingModel(model: ModelChoice) {
    setConfirming({
      title: "Change the embedding model",
      warning: `The hub takes no question until its passages are rebuilt by ${model.name}. Until then you may choose another embedding model, which starts the rebuild again.`,
      change: { embedding_model: model },
    });
  }

  const answeringOptions = optionsFor(current.models, "answering");
  // The installation's default first, which the hub follows when it is changed; then each model by name, which stays.
  const answeringEntries = [
    { value: INSTALLATION_DEFAULT, label: `The installation's default (now ${current.default_answering_model.name})` },
    ...answeringOptions,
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
      <div className="grid gap-4 md:grid-cols-2">
        <Select
          label="Model policy"
          options={POLICIES}
          value={current.policy}
          disabled={readOnly || sending.pending}
          onChange={(e) => choosePolicy(e.target.value as ModelPolicy)}
        />
        <Select
          label="Answering model"
          options={answeringEntries}
          value={current.answering_model.installation_default ? INSTALLATION_DEFAULT : keyOf(current.answering_model)}
          disabled={readOnly || sending.pending}
          hint={replacedMark(current.replaced_models, "answering")}
          onChange={(e) =>
            void sending.run({
              answering_model: e.target.value === INSTALLATION_DEFAULT ? INSTALLATION_DEFAULT : modelOf(e.target.value),
            })
          }
        />
        <Select
          label="Embedding model"
          options={optionsFor(current.models, "embedding")}
          value={keyOf(current.embedding_model)}
          disabled={readOnly || sending.pending}
          hint={replacedMark(current.replaced_models, "embedding")}
          onChange={(e) => chooseEmbeddingModel(modelOf(e.target.value))}
        />
        <Select
          label="Scan's model"
          options={[{ value: "", label: "Same as the answering model" }, ...answeringOptions]}
          value={current.scan_model ? keyOf(current.scan_model) : ""}
          disabled={readOnly || sending.pending}
          hint={replacedMark(current.replaced_models, "scan")}
          onChange={(e) => void sending.run({ scan_model: e.target.value ? modelOf(e.target.value) : null })}
        />
      </div>
      {confirming && (
        <FormModal
          title={confirming.title}
          isOpen
          onClose={() => setConfirming(null)}
          onSubmit={() => send(confirming.change)}
          submitLabel="Change"
          pendingLabel="Changing..."
          errorFallback="Failed to change the hub's models"
        >
          <p className="text-sm text-[#434655]">{confirming.warning}</p>
        </FormModal>
      )}
    </Frame>
  );
}

function Frame({ children }: { children: React.ReactNode }) {
  return (
    <section className="space-y-4 rounded-lg border border-[#C3C6D7] bg-white p-5">
      <div>
        <h2 className="text-xl font-semibold text-[#0B1C30]">Models</h2>
        <p className="mt-1 text-[13px] text-[#737686]">
          Which models answer the hub&apos;s questions, turn its text into searchable form and scan it.
        </p>
      </div>
      {children}
    </section>
  );
}
