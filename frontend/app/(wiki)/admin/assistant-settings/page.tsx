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
    <AdminScreenFrame segment="assistant-settings">
      <SettingsSections
        sections={[
          {
            id: "assistant",
            title: "Assistant",
            intro: "A change applies from the next question.",
            content: <AssistantSection />,
          },
          {
            id: "usage-limits",
            title: "Usage limits",
            intro: "Tokens are counted in and out; a day starts at 00:00 UTC.",
            content: <UsageLimitsSection />,
          },
          {
            id: "indexing-settings",
            title: "Indexing settings",
            intro: "Passages already made stay, and nothing is rebuilt.",
            content: <IndexingSection />,
          },
        ]}
      />
    </AdminScreenFrame>
  );
}
