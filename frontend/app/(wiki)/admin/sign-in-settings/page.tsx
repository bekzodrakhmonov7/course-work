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
    <AdminScreenFrame
      segment="sign-in-settings"
      intro="How people sign in and how long they stay signed in, and what holds back failed sign-ins and floods of requests. Each section is saved on its own."
    >
      <SettingsSections
        sections={[
          {
            id: "two-step-sign-in",
            title: "Two-step sign-in",
            intro: "Signing in with the password and then a code from the user's authenticator.",
            content: <TwoStepSignInSection />,
          },
          {
            id: "password-rule",
            title: "Password rule",
            intro:
              "How long a password may be. The rest of the rule stays: no unsafe password, no word of one's name or address.",
            content: <PasswordRuleSection />,
          },
          {
            id: "sessions",
            title: "Sessions",
            intro:
              "How long a signed-in browser stays signed in: it is signed out after some time unused, and some time after sign-in however used.",
            content: <SessionsSection />,
          },
          {
            id: "lockout",
            title: "Lockout",
            intro:
              "When failed sign-ins close sign-in for an address, and for how long. A lockout already started keeps its end.",
            content: <LockoutSection />,
          },
          {
            id: "request-limit",
            title: "Request limit",
            intro:
              "How many requests one network address may send a minute; past it the wiki refuses until the minute is over.",
            content: <RequestLimitSection />,
          },
        ]}
      />
    </AdminScreenFrame>
  );
}
