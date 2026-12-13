"use client";

import { AdminScreenFrame } from "@/components/shell";
import { SettingsSections } from "@/components/settings-sections";
import { LockoutSection } from "./lockout-section";
import { PasswordRuleSection } from "./password-rule-section";
import { RequestLimitSection } from "./request-limit-section";
import { SessionsSection } from "./sessions-section";
import { TwoStepSignInSection } from "./two-step-sign-in-section";

/**
 * The wiki-wide settings of signing in, for system administrators: two-step sign-in, the password rule, sessions, the
 * lockout and the request limit, each a section saved on its own.
 */
export default function SignInSettingsPage() {
  return (
    <AdminScreenFrame segment="sign-in-settings">
      <SettingsSections
        sections={[
          { id: "two-step-sign-in", title: "Two-step sign-in", content: <TwoStepSignInSection /> },
          {
            id: "password-rule",
            title: "Password rule",
            intro: "Unsafe passwords and words from one's name or address stay refused.",
            content: <PasswordRuleSection />,
          },
          {
            id: "sessions",
            title: "Sessions",
            intro: "A change applies to open sessions too, at their next request.",
            content: <SessionsSection />,
          },
          {
            id: "lockout",
            title: "Lockout",
            intro: "A lockout already started keeps its end.",
            content: <LockoutSection />,
          },
          {
            id: "request-limit",
            title: "Request limit",
            intro: "Past the limit the wiki refuses requests until the minute is over.",
            content: <RequestLimitSection />,
          },
        ]}
      />
    </AdminScreenFrame>
  );
}
