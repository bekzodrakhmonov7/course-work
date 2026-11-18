"use client";

import { Suspense, useState, useEffect, type FormEvent } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { useAuth } from "@/components/auth-provider";
import { ApiError, LOCKOUT } from "@/lib/api";
import { SignedOutCard } from "@/components/signed-out-card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { PasswordToggle } from "@/components/ui/password-toggle";
import { Spinner } from "@/components/ui/spinner";
import { ErrorBanner } from "@/components/ui/error-banner";
import { useAsyncAction } from "@/components/ui/use-async-action";

// The wiki emails a user at most one unlock link a minute.
const UNLOCK_LINK_INTERVAL_MS = 60_000;

export default function LoginPage() {
  // useSearchParams needs a Suspense boundary.
  return (
    <Suspense fallback={null}>
      <Login />
    </Suspense>
  );
}

function Login() {
  const router = useRouter();
  // The pages an unlock link and a reset link open send the person here once the link is used.
  const query = useSearchParams();
  const note = query.has("reset")
    ? "Your password was changed. You can sign in now."
    : query.has("unlocked")
      ? "You can sign in again."
      : null;
  const { signIn, requestUnlockLink, user } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  // The address the last sign-in was refused for because it is locked out, as it was typed.
  const [lockedOutAddress, setLockedOutAddress] = useState<string | null>(null);
  const [linkAsked, setLinkAsked] = useState(false);
  // The button rests after a press until the wiki would email another link.
  const [linkButtonResting, setLinkButtonResting] = useState(false);

  useEffect(() => {
    if (user) router.push("/dashboard");
  }, [user, router]);

  useEffect(() => {
    if (!linkButtonResting) return;
    const timer = setTimeout(() => setLinkButtonResting(false), UNLOCK_LINK_INTERVAL_MS);
    return () => clearTimeout(timer);
  }, [linkButtonResting]);

  // Validation failures and API rejections both surface through the banner.
  const submit = useAsyncAction(
    async () => {
      setLockedOutAddress(null);
      setLinkAsked(false);
      if (!email.trim()) throw new Error("Email is required");
      if (!password) throw new Error("Password is required");
      try {
        await signIn(email, password);
      } catch (err) {
        if (err instanceof ApiError && err.code === LOCKOUT) setLockedOutAddress(email);
        throw err;
      }
      router.push("/dashboard");
    },
    { fallback: "Login failed" }
  );

  const askForLink = useAsyncAction(
    async () => {
      if (lockedOutAddress === null) return;
      await requestUnlockLink(lockedOutAddress);
      setLinkAsked(true);
      setLinkButtonResting(true);
    },
    { fallback: "The link could not be asked for" }
  );

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void submit.run();
  }

  return (
    <SignedOutCard title="Sign in to Course Work" subtitle="Continue your knowledge journey">
      <form onSubmit={handleSubmit} noValidate className="w-full space-y-4">
        {note && !submit.error && (
          <p role="status" className="text-center text-sm text-[#0F172A]">
            {note}
          </p>
        )}
        <ErrorBanner message={submit.error} />

        {lockedOutAddress !== null && (
          <div className="space-y-2">
            <ErrorBanner message={askForLink.error} />
            <Button
              type="button"
              variant="secondary"
              className="w-full"
              disabled={askForLink.pending || linkButtonResting}
              onClick={() => void askForLink.run()}
            >
              Email me a link
            </Button>
            {/* The same words whatever the address: nothing here says whether it has an account. */}
            {linkAsked && (
              <p role="status" className="text-center text-sm text-[#0F172A]">
                If this address has an account, we&apos;ve sent a link to it.
              </p>
            )}
          </div>
        )}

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

        <Input
          id="password"
          label="Password"
          type={showPassword ? "text" : "password"}
          placeholder="Enter your password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="current-password"
          trailing={
            <PasswordToggle shown={showPassword} onToggle={() => setShowPassword(!showPassword)} />
          }
        />

        <div className="text-right">
          <Link href="/forgot-password" className="text-sm text-[#2563EB] hover:underline">
            Forgot password?
          </Link>
        </div>

        {/* Submit */}
        <Button
          type="submit"
          size="lg"
          className="w-full bg-[#2563EB] hover:bg-[#1D4ED8] text-white shadow-sm active:scale-[0.98]"
          disabled={submit.pending}
        >
          {submit.pending ? (
            <span className="flex items-center gap-2">
              <Spinner className="h-4 w-4 border-white" />
              Signing in...
            </span>
          ) : (
            "Sign in"
          )}
        </Button>
      </form>
    </SignedOutCard>
  );
}
