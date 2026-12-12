"use client";

import { AdminScreenFrame } from "@/components/shell";
import { Loaded } from "@/components/ui/loaded";
import { useResource } from "@/components/ui/use-resource";
import { WholeNumberSettingsForm, type WholeNumberField } from "@/components/whole-number-settings-form";
import type { AssistantSettings } from "@/lib/api";

const FIELDS: WholeNumberField<keyof AssistantSettings>[] = [
  {
    name: "chat_exchanges_sent",
    label: "Exchanges sent with a question",
    hint: "The last questions of the chat session, each with its answer, that the model receives; 0 for none.",
  },
  {
    name: "sentences_given",
    label: "Sentences given",
    hint: "The best sentences of the passages found, which the answer quotes.",
  },
  {
    name: "prompt_max_tokens",
    label: "Prompt token budget",
    hint: "Over it, the oldest exchanges, then the worst sentences, are left out. Nothing is refused.",
  },
  {
    name: "question_max_chars",
    label: "Longest question allowed, in characters",
    hint: "A longer question is refused; the question box counts against it.",
  },
  {
    name: "answer_first_token_wait_seconds",
    label: "Wait for the first token, in seconds",
    hint: "Past it, the question ends failed.",
  },
  {
    name: "answer_between_tokens_wait_seconds",
    label: "Wait between tokens, in seconds",
    hint: "Past it, the question ends failed. The whole answer has no cap.",
  },
];

/**
 * What the assistant is given and waits for, for system administrators: one set for the whole wiki, holding from the
 * next question. The bounds are the server's: a value outside them is refused with its sentence.
 */
export default function AssistantPage() {
  const settingsRes = useResource((api) => api.assistant.get(), [], {
    fallback: "Failed to load the assistant's settings",
  });

  return (
    <AdminScreenFrame
      segment="assistant"
      intro="What the assistant gives the answering model with a question, the longest question it takes, and how long it waits for an answer."
    >
      <Loaded resource={settingsRes}>
        {(settings) => (
          <WholeNumberSettingsForm
            values={settings}
            fields={FIELDS}
            save={(api, values) => api.assistant.set(values)}
            savedSentence={() => "Saved. It holds from the next question."}
            fallback="Failed to save the assistant's settings"
          />
        )}
      </Loaded>
    </AdminScreenFrame>
  );
}
