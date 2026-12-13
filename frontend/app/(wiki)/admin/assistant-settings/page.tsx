"use client";

import { AdminScreenFrame } from "@/components/shell";
import { SettingsSections } from "@/components/settings-sections";
import { AssistantSection } from "./assistant-section";
import { IndexingSection } from "./indexing-section";
import { UsageLimitsSection } from "./usage-limits-section";

/**
 * The wiki-wide settings of the assistant and of indexing, for system administrators: what the assistant gives the
 * answering model and waits for, the usage limits, and the indexing settings, each a section saved on its own.
 */
export default function AssistantSettingsPage() {
  return (
    <AdminScreenFrame
      segment="assistant-settings"
      intro="What the assistant gives the answering model, how much it may be used, and how content is indexed for it. Each section is saved on its own."
    >
      <SettingsSections
        sections={[
          {
            id: "assistant",
            title: "Assistant",
            intro:
              "What the assistant gives the answering model with a question, the longest question it takes, and how long it waits for an answer.",
            content: <AssistantSection />,
          },
          {
            id: "usage-limits",
            title: "Usage limits",
            intro:
              "How many questions a person may ask a minute, and how many tokens a person and a hub may use a day.",
            content: <UsageLimitsSection />,
          },
          {
            id: "indexing-settings",
            title: "Indexing settings",
            intro: "How indexing is tuned to the server, and the size of the passages text is cut into.",
            content: <IndexingSection />,
          },
        ]}
      />
    </AdminScreenFrame>
  );
}
