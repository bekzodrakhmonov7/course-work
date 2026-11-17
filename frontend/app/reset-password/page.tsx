"use client";

import { Suspense, useState, type FormEvent } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { useAuth } from "@/components/auth-provider";
import { SignedOutCard } from "@/components/signed-out-card";
import { isApiError } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { ErrorBanner } from "@/components/ui/error-banner";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { PasswordToggle } from "@/components/ui/password-toggle";
import { PasswordRequirements } from "@/components/ui/password-requirements";
import { PASSWORD_REFUSALS, refusedRequirement } from "@/lib/password-rule";

/** The API's refusal of one particular password. */
interface Refusal {
  password: string;
  requirement: string;
}

/**
 * Where a reset link leads: <public address>/reset-password?token=<token>.
 * Like the page that accepts an invitation, it is outside the session gate,
 * never redirects on an existing session, and replaces that session on success.
 */
export default function ResetPasswordPage() {
  return (
    // useSearchParams needs a Suspense boundary.
    <Suspense fallback={null}>
      <ResetPassword />
    </Suspense>
  );
}

function ResetPassword() {
  const router = useRouter();
  const token = useSearchParams().get("token") ?? "";
  const { resetPassword } = useAuth();
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  // One state for every reason a link cannot be used; the page never learns which it was.
  const [notValid, setNotValid] = useState(!token);
  const [refusal, setRefusal] = useState<Refusal | null>(null);

  const submit = useAsyncAction(
    async () => {
      // Whose link this is is not known here: the server judges the email and name requirements.
      const failed = refusedRequirement(password, {});
      if (failed) throw new Error(PASSWORD_REFUSALS[failed]);
      try {
        await resetPassword({ token, password });
      } catch (err) {
        if (isApiError(err, "gone")) {
          setNotValid(true);
          return;
        }
        if (isApiError(err) && err.code === "password_refused" && err.requirement) {
          setRefusal({ password, requirement: err.requirement });
        }
        throw err;
      }
      router.replace("/dashboard");
    },
    { fallback: "The password could not be set" }
  );

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void submit.run();
  }

  if (notValid) {
    return (
      <SignedOutCard title="Reset link no longer valid">
        <p role="alert" className="w-full text-center text-sm text-[#0F172A]">
          This reset link is no longer valid.
        </p>
        <footer className="mt-6 text-center">
          <Link href="/forgot-password" className="text-sm text-[#2563EB] font-bold hover:underline">
            Ask for a new link
          </Link>
        </footer>
      </SignedOutCard>
    );
  }

  return (
    <SignedOutCard title="Set a new password" subtitle="Choose the password you will sign in with">
      <form onSubmit={handleSubmit} noValidate className="w-full space-y-4">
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

        <PasswordRequirements
          password={password}
          refused={refusal?.password === password ? refusal.requirement : null}
        />

        <Button
          type="submit"
          size="lg"
          className="w-full bg-[#2563EB] hover:bg-[#1D4ED8] text-white shadow-sm active:scale-[0.98]"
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
