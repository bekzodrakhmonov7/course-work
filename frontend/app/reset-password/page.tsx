"use client";

import { useState } from "react";
import Link from "next/link";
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
 * Where a reset link leads: <public address>/reset-password?token=<token>.
 * Like the page that accepts an invitation, it is outside the session gate
 * and never redirects on an existing session. Unlike it, it opens no session
 * (ADR-0010): the person lands on the sign-in page, and an existing session is left alone.
 */
export default function ResetPasswordPage() {
  return (
    <EmailedLinkPage>
      <ResetPassword />
    </EmailedLinkPage>
  );
}

function ResetPassword() {
  const { resetPassword } = useAuth();
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const rule = usePasswordRule();

  const { notValid, submit, refused, onSubmit } = useEmailedLink({
    async use(token) {
      // Whose link this is is not known here: the server judges the email and name requirements.
      const failed = refusedRequirement(password, {}, rule);
      if (failed) throw new Error(passwordRefusal(failed, rule));
      await resetPassword({ token, password });
    },
    password,
    fallback: "The password could not be set",
    landsOn: "/login?reset=1",
  });

  if (notValid) {
    return (
      <SignedOutCard title="Reset link no longer valid">
        <p role="alert" className="w-full text-center text-sm text-fg">
          This reset link is no longer valid.
        </p>
        <footer className="mt-6 text-center">
          <Link href="/forgot-password" className="text-sm text-accent font-semibold hover:underline">
            Ask for a new link
          </Link>
        </footer>
      </SignedOutCard>
    );
  }

  return (
    <SignedOutCard title="Set a new password" subtitle="Choose the password you will sign in with">
      <form onSubmit={onSubmit} noValidate className="w-full space-y-4">
        <ErrorBanner message={submit.error} />

        <Input
          id="new-password"
          label="New password"
          type={showPassword ? "text" : "password"}
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="new-password"
          autoFocus
          trailing={<PasswordToggle shown={showPassword} onToggle={() => setShowPassword(!showPassword)} />}
        />

        <PasswordRequirements rule={rule} password={password} refused={refused} />

        <Button
          type="submit"
          size="lg"
          className="w-full bg-accent hover:bg-accent-hover text-white"
          disabled={submit.pending}
        >
          {submit.pending ? (
            <span className="flex items-center gap-2">
              <Spinner className="h-4 w-4 border-white" />
              Setting...
            </span>
          ) : (
            "Set new password"
          )}
        </Button>
      </form>
    </SignedOutCard>
  );
}
