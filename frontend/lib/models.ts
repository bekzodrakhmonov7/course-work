import type { ModelChoice, ModelPolicy, ProviderLocation } from "@/lib/api";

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
