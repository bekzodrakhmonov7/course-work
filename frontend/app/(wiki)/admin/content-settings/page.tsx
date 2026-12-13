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
    <AdminScreenFrame
      segment="content-settings"
      intro="How long deleted pages and question records are kept, and how large an attachment may be. Each section is saved on its own."
    >
      <SettingsSections
        sections={[
          {
            id: "period-of-restoring",
            title: "Period of restoring",
            intro: "For how many days a deleted page can be restored before it is gone for good.",
            content: <PeriodOfRestoringSection />,
          },
          {
            id: "question-records",
            title: "Question records",
            intro:
              "For how many days the wiki keeps the record of a question, whatever the asker does with their chat session.",
            content: <QuestionRecordsSection />,
          },
          {
            id: "attachment-limits",
            title: "Attachment limits",
            intro:
              "The largest file an editor may upload, and the largest a Word, Excel or PowerPoint file may unpack to.",
            content: <AttachmentLimitsSection />,
          },
        ]}
      />
    </AdminScreenFrame>
  );
}
