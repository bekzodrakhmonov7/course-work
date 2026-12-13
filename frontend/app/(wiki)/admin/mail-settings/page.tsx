"use client";

import { AdminScreenFrame } from "@/components/shell";
import { SettingsSections } from "@/components/settings-sections";
import { LinkIntervalSection } from "./link-interval-section";
import { LinkLifetimesSection } from "./link-lifetimes-section";
import { MailSection } from "./mail-section";

/**
 * The wiki-wide settings of the wiki's mail, for system administrators: the mail server, and the lifetimes and the
 * interval of the links it emails, each a section saved on its own.
 */
export default function MailSettingsPage() {
  return (
    <AdminScreenFrame
      segment="mail-settings"
      intro="The mail server the wiki sends its mail through, and how long the links it emails work. Each section is saved on its own."
    >
      <SettingsSections
        sections={[
          {
            id: "mail",
            title: "Mail server",
            intro:
              "The mail server invitations, reset links and unlock links are sent through. Without one nobody can be invited.",
            content: <MailSection />,
          },
          {
            id: "link-lifetimes",
            title: "Link lifetimes",
            intro:
              "For how many hours a link the wiki emails works: the link of an invitation and the link that resets a forgotten password.",
            content: <LinkLifetimesSection />,
          },
          {
            id: "link-interval",
            title: "Link interval",
            intro: "How long the wiki waits before it emails a user another reset link or another unlock link.",
            content: <LinkIntervalSection />,
          },
        ]}
      />
    </AdminScreenFrame>
  );
}
