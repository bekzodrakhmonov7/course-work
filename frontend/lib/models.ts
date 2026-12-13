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

/**
 * The first half of the model label under an answer: which model wrote it; null when no model was asked, as under a
 * "not found" the search ended. Whether the question left the organisation is the other half (`whereTheQuestionWent`).
 */
export const writtenBy = (model: ModelLabel): string | null =>
  model.name !== null && model.provider !== null
    ? `Written by ${modelName({ provider: model.provider, name: model.name })}`
    : null;

/** Whether a question left the organisation: the other half of the model label, said alone under an error that left
 * no answer to label (FR-19). */
export const whereTheQuestionWent = (location: ProviderLocation): string => WHERE_THE_QUESTION_WENT[location];

/** Where a hub's questions may go under its model policy, as every member is told under the question box (FR-18). */
export const WHERE_QUESTIONS_GO: Record<ModelPolicy, string> = {
  local_only: "This hub's questions stay on the organisation's own servers",
  any_configured_provider: "This hub's questions may be sent to a cloud provider outside the organisation",
};

/** Whether a question left the organisation: sent to a cloud provider by the hub's embedding model or answering model. */
const WHERE_THE_QUESTION_WENT: Record<ProviderLocation, string> = {
  on_premises: "Your question stayed on the organisation's own servers",
  cloud: "Your question was sent to a cloud provider outside the organisation",
};
