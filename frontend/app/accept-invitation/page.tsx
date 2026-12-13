"use client";

import { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { EmailedLinkPage, useEmailedLink } from "@/components/emailed-link";
import { SignedOutCard } from "@/components/signed-out-card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { ErrorBanner } from "@/components/ui/error-banner";
import { PasswordToggle } from "@/components/ui/password-toggle";
import { PasswordRequirements, usePasswordRule } from "@/components/ui/password-requirements";
import { passwordRefusal, refusedRequirement } from "@/lib/password-rule";

/**
 * Where an invitation link leads: <public address>/accept-invitation?token=<token>.
 * The page is outside the session gate. It works signed out, and it works
 * while someone else is signed in: it never redirects on an existing session,
 * and accepting replaces that session.
 */
export default function AcceptInvitationPage() {
  return (
    <EmailedLinkPage>
      <AcceptInvitation />
    </EmailedLinkPage>
  );
}

function AcceptInvitation() {
  const { acceptInvitation } = useAuth();
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const rule = usePasswordRule();

  const { notValid, submit, refused, onSubmit } = useEmailedLink({
    async use(token) {
      const name = fullName.trim();
      if (!name) throw new Error("Your name is required");
      // The invited address is not known here: the server judges that requirement.
      const failed = refusedRequirement(password, { name }, rule);
      if (failed) throw new Error(passwordRefusal(failed, rule));
      await acceptInvitation({ token, full_name: name, password });
    },
    password,
    fallback: "The invitation could not be accepted",
  });

  if (notValid) {
    return (
      <SignedOutCard title="Invitation no longer valid">
        <p role="alert" className="w-full text-center text-sm text-fg">
          This invitation is no longer valid. Ask a system administrator for a new one.
        </p>
      </SignedOutCard>
    );
  }

  return (
    <SignedOutCard title="Accept your invitation" subtitle="Choose your name and a password">
      <form onSubmit={onSubmit} noValidate className="w-full space-y-4">
        <ErrorBanner message={submit.error} />

        <Input
          id="full-name"
          label="Full name"
          type="text"
          value={fullName}
          onChange={(e) => setFullName(e.target.value)}
          autoComplete="name"
          maxLength={200}
          autoFocus
        />

        <Input
          id="password"
          label="Password"
          type={showPassword ? "text" : "password"}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="new-password"
          trailing={<PasswordToggle shown={showPassword} onToggle={() => setShowPassword(!showPassword)} />}
        />

        {/* The name is the one being typed; the invited address is not known here. */}
        <PasswordRequirements rule={rule} password={password} name={fullName} refused={refused} />

        <Button
          type="submit"
          size="lg"
          className="w-full bg-accent hover:bg-accent-hover text-white"
          disabled={submit.pending}
        >
          {submit.pending ? (
            <span className="flex items-center gap-2">
              <Spinner className="h-4 w-4 border-white" />
              Accepting...
            </span>
          ) : (
            "Accept invitation"
          )}
        </Button>
      </form>
    </SignedOutCard>
  );
}
