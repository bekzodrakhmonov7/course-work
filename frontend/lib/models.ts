import type { ModelChoice, ModelLabel, ModelPolicy, ProviderLocation } from "@/lib/api";

/** How each model policy reads. */
export const POLICY_LABELS: Record<ModelPolicy, string> = {
  local_only: "Local only",
  any_configured_provider: "Any configured provider",
};

/**
 * The entry of the installation's default in a select of models, a value no model's key takes; the value the API takes
 * for a hub's answering model that follows the default too.
 */
export const INSTALLATION_DEFAULT = "installation_default";

/** A model as a select's value: its provider's name and its own, either of which may hold any character. */
export const keyOf = (model: ModelChoice): string => JSON.stringify([model.provider, model.name]);

/** The model a select's value (`keyOf`) names. */
export const modelOf = (key: string): ModelChoice => {
  const [provider, name] = JSON.parse(key) as [string, string];
  return { provider, name };
};

/** A model by name with its provider's: "bge-m3 (local)". */
export const modelName = (model: ModelChoice): string => `${model.name} (${model.provider})`;

/** A model by name with its provider's and where that runs: "bge-m3 (local, on-premises)". */
export const modelNameWhere = (model: ModelChoice, location: ProviderLocation): string =>
  `${model.name} (${model.provider}, ${location === "on_premises" ? "on-premises" : "cloud"})`;

/** The model label under an answer: which model wrote it and whether the question left the organisation. */
export const modelLabel = (model: ModelLabel): string => `Written by ${modelName(model)} · ${WHERE_THE_QUESTION_WENT[model.location]}`;

/** Whether a question left the organisation, by where the provider that answered it runs. */
const WHERE_THE_QUESTION_WENT: Record<ProviderLocation, string> = {
  on_premises: "Your question stayed on the organisation's own servers",
  cloud: "Your question was sent to a cloud provider outside the organisation",
};
