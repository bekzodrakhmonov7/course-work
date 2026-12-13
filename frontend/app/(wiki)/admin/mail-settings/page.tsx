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
    <AdminScreenFrame segment="mail-settings">
      <SettingsSections
        sections={[
          {
            id: "mail",
            title: "Mail server",
            intro: "Without it no invitation, reset link or unlock link can be sent.",
            content: <MailSection />,
          },
          {
            id: "link-lifetimes",
            title: "Link lifetimes",
            intro: "A link sent before a change keeps its expiry.",
            content: <LinkLifetimesSection />,
          },
          {
            id: "link-interval",
            title: "Link interval",
            intro: "Applies to reset links and unlock links.",
            content: <LinkIntervalSection />,
          },
        ]}
      />
    </AdminScreenFrame>
  );
}
