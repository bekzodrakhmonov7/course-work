"use client";

import { LoadedSettings } from "@/components/settings-sections";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm, type WholeNumberField } from "@/components/whole-number-settings-form";
import { howMany } from "@/lib/deleted-pages";
import type { AssistantSettings } from "@/lib/api";

const FIELDS: WholeNumberField<keyof AssistantSettings>[] = [
  {
    name: "chat_exchanges_sent",
    label: "Exchanges sent with a question",
    description: "The last questions of the chat session, each with its answer; 0 for none.",
    unit: "exchanges",
  },
  {
    name: "sentences_given",
    label: "Sentences given",
    description: "The best sentences of the passages found, which the answer quotes.",
    unit: "sentences",
  },
  {
    name: "neighbours_each_side",
    label: "Neighbours to each side",
    description: "The sentences next to each of them in its passage, given with it; 0 for none.",
    unit: "sentences",
    bounds: "0 to 3",
  },
  {
    name: "prompt_max_tokens",
    label: "Prompt token budget",
    description: "Over it the oldest exchanges, then the worst sentences, are left out.",
    unit: "tokens",
  },
  { name: "question_max_chars", label: "Longest question", unit: "characters" },
  {
    name: "answer_first_token_wait_seconds",
    label: "Wait for the first token",
    description: "Past it the question ends failed.",
    unit: "seconds",
  },
  {
    name: "answer_between_tokens_wait_seconds",
    label: "Wait between tokens",
    description: "Past it the question ends failed; the whole answer has no time limit.",
    unit: "seconds",
  },
];

/** The neighbours given with each chosen sentence, as the sentence in effect says them. */
function neighbours(eachSide: number): string {
  return eachSide === 0 ? "no neighbour" : `${howMany(eachSide, "neighbour")} to each side`;
}

/**
 * What the assistant is given and waits for, for system administrators: one set for the whole wiki, holding from the
 * next question. The bounds are the server's: a value outside them is refused with its sentence.
 */
export function AssistantSection() {
  const settingsRes = useResource((api) => api.assistant.get(), [], {
    fallback: "Failed to load the assistant's settings",
  });

  return (
    <LoadedSettings resource={settingsRes}>
      {(settings) => (
        <WholeNumberSettingsForm
          values={settings}
          fields={FIELDS}
          save={(api, values) => api.assistant.set(values)}
          sentence={(a) =>
            `With a question of up to ${a.question_max_chars} characters the answering model is given ` +
            `${howMany(a.sentences_given, "sentence")}, each with ` +
            `${neighbours(a.neighbours_each_side)}, and ` +
            `${a.chat_exchanges_sent === 0 ? "no earlier exchange" : `the last ${howMany(a.chat_exchanges_sent, "exchange")}`}, ` +
            `within ${a.prompt_max_tokens} tokens. Its first token is waited for ` +
            `${howMany(a.answer_first_token_wait_seconds, "second")}, each one after ` +
            `${howMany(a.answer_between_tokens_wait_seconds, "second")}.`
          }
          fallback="Failed to save the assistant's settings"
        />
      )}
    </LoadedSettings>
  );
}
