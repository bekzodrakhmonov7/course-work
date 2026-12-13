"use client";

import { AdminScreenFrame } from "@/components/shell";
import { SettingsSections } from "@/components/settings-sections";
import { AttachmentLimitsSection } from "./attachment-limits-section";
import { PeriodOfRestoringSection } from "./period-of-restoring-section";
import { QuestionRecordsSection } from "./question-records-section";

/**
 * The wiki-wide settings of what the wiki keeps, for system administrators: the period of restoring, the period of
 * question records and the attachment limits, each a section saved on its own.
 */
export default function ContentSettingsPage() {
  return (
    <AdminScreenFrame segment="content-settings">
      <SettingsSections
        sections={[
          {
            id: "period-of-restoring",
            title: "Period of restoring",
            intro: "After it a deleted page is gone for good.",
            content: <PeriodOfRestoringSection />,
          },
          {
            id: "question-records",
            title: "Question records",
            intro: "A record is kept whatever its asker does with the chat session.",
            content: <QuestionRecordsSection />,
          },
          { id: "attachment-limits", title: "Attachment limits", content: <AttachmentLimitsSection /> },
        ]}
      />
    </AdminScreenFrame>
  );
}
