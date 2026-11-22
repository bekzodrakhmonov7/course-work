"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { useAuth } from "@/components/auth-provider";
import { SignedOutCard } from "@/components/signed-out-card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Spinner } from "@/components/ui/spinner";
import { ErrorBanner } from "@/components/ui/error-banner";
import { useAsyncAction } from "@/components/ui/use-async-action";

/**
 * The "forgot password" form, reached from the sign-in page. It asks for a
 * reset link by email and then says the same thing whatever the address:
 * nothing here reveals whether an address belongs to a user.
 */
export default function ForgotPasswordPage() {
  const { requestPasswordReset } = useAuth();
  const [email, setEmail] = useState("");
  const [asked, setAsked] = useState(false);

  const submit = useAsyncAction(
    async () => {
      const address = email.trim();
      if (!address) throw new Error("Email is required");
      await requestPasswordReset(address);
      setAsked(true);
    },
    { fallback: "The reset link could not be asked for" }
  );

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void submit.run();
  }

  if (asked) {
    return (
      <SignedOutCard title="Check your email">
        <p role="status" className="w-full text-center text-sm text-[#0F172A]">
          If this email address belongs to a user, we have sent it a link to set a new password.
        </p>
        <p className="mt-2 w-full text-center text-sm text-[#6B7280]">The link works once, until the time the email names.</p>
        <BackToSignIn />
      </SignedOutCard>
    );
  }

  return (
    <SignedOutCard title="Forgot your password?" subtitle="Enter your email address and we will send you a reset link">
      <form onSubmit={handleSubmit} noValidate className="w-full space-y-4">
        <ErrorBanner message={submit.error} />

        <Input
          id="email"
          label="Email"
          type="email"
          placeholder="you@example.com"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          autoComplete="email"
          autoFocus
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
              Sending...
            </span>
          ) : (
            "Send reset link"
          )}
        </Button>
      </form>
      <BackToSignIn />
    </SignedOutCard>
  );
}

function BackToSignIn() {
  return (
    <footer className="mt-6 text-center">
      <Link href="/login" className="text-sm text-[#2563EB] font-bold hover:underline">
        Back to sign in
      </Link>
    </footer>
  );
}
