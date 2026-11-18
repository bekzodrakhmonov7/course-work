"use client";

import { Suspense, useState, useEffect, type FormEvent } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Link from "next/link";
import { useAuth } from "@/components/auth-provider";
import { ApiError, CODE_NEEDED, LOCKOUT } from "@/lib/api";
import { SignedOutCard } from "@/components/signed-out-card";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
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
  // The second step: the password was accepted and the user has an authenticator.
  const [codeNeeded, setCodeNeeded] = useState(false);
  const [code, setCode] = useState("");
  // On the second step, a recovery code is typed in place of the code from the authenticator.
  const [usingRecoveryCode, setUsingRecoveryCode] = useState(false);
  // The box on the second step. Unticked every time the step is shown, so that no browser is remembered by accident.
  const [rememberBrowser, setRememberBrowser] = useState(false);
  // For how many days a browser is remembered, as the "code needed" answer said; null while remembering is off.
  const [rememberedBrowserDays, setRememberedBrowserDays] = useState<number | null>(null);
  // How many recovery codes are left, once one has signed the person in.
  const [recoveryCodesLeft, setRecoveryCodesLeft] = useState<number | null>(null);
  // The address the last sign-in was refused for because it is locked out, as it was typed.
  const [lockedOutAddress, setLockedOutAddress] = useState<string | null>(null);
  const [linkAsked, setLinkAsked] = useState(false);
  // The button rests after a press until the wiki would email another link.
  const [linkButtonResting, setLinkButtonResting] = useState(false);

  useEffect(() => {
    // Not from the code step: it goes on by itself, and after a recovery code only once it has said how many are left.
    if (user && !codeNeeded) router.push("/dashboard");
  }, [user, codeNeeded, router]);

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
      if (codeNeeded && !code.trim()) {
        throw new Error(usingRecoveryCode ? "Recovery code is required" : "Code is required");
      }
      let left: number | undefined;
      try {
        // The address and the password go again with the code: the server keeps nothing between the steps.
        const remember_browser = codeNeeded && !usingRecoveryCode && rememberBrowser;
        left = (await signIn({ email, password, code: codeNeeded ? code : undefined, remember_browser }))
          .recoveryCodesLeft;
      } catch (err) {
        if (err instanceof ApiError && err.code === CODE_NEEDED) {
          // Not a failure: the next step.
          setRememberedBrowserDays(err.rememberedBrowserDays ?? null);
          setCodeNeeded(true);
          return;
        }
        if (err instanceof ApiError && err.code === LOCKOUT) setLockedOutAddress(email);
        throw err;
      }
      if (left === undefined) router.push("/dashboard");
      else setRecoveryCodesLeft(left);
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

  function swapCodeField() {
    setUsingRecoveryCode(!usingRecoveryCode);
    setRememberBrowser(false);
    setCode("");
    submit.reset();
  }

  if (recoveryCodesLeft !== null) {
    return (
      <SignedOutCard title="Sign in to Course Work" subtitle="Continue your knowledge journey">
        <div className="w-full space-y-4">
          <p role="status" className="text-center text-sm text-[#0F172A]">
            You signed in with a recovery code.{" "}
            {recoveryCodesLeft === 1 ? "1 recovery code is left." : `${recoveryCodesLeft} recovery codes are left.`}
          </p>
          <Button
            type="button"
            size="lg"
            className="w-full bg-[#2563EB] hover:bg-[#1D4ED8] text-white shadow-sm active:scale-[0.98]"
            onClick={() => router.push("/dashboard")}
          >
            Continue
          </Button>
        </div>
      </SignedOutCard>
    );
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

        {codeNeeded ? (
          <>
            {usingRecoveryCode ? (
              <>
                <p className="text-center text-sm text-[#0F172A]">Enter one of your recovery codes.</p>
                <Input
                  // A field of its own, not the code field relabelled: the browser must not offer a code here.
                  key="recovery-code"
                  id="recovery-code"
                  label="Recovery code"
                  placeholder="XXXX-XXXX-XXXX-XXXX"
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  autoComplete="off"
                  autoCapitalize="characters"
                  spellCheck={false}
                  autoFocus
                />
              </>
            ) : (
              <>
                <p className="text-center text-sm text-[#0F172A]">Enter the code from your authenticator.</p>
                <Input
                  key="code"
                  id="code"
                  label="Code"
                  inputMode="numeric"
                  placeholder="123456"
                  value={code}
                  onChange={(e) => setCode(e.target.value)}
                  autoComplete="one-time-code"
                  autoFocus
                />
                {rememberedBrowserDays !== null && (
                  <Checkbox
                    label={`Don't ask for a code in this browser for ${
                      rememberedBrowserDays === 1 ? "1 day" : `${rememberedBrowserDays} days`
                    }`}
                    checked={rememberBrowser}
                    onChange={(e) => setRememberBrowser(e.target.checked)}
                  />
                )}
              </>
            )}
            <div className="flex justify-between">
              <button type="button" className="text-sm text-[#2563EB] hover:underline" onClick={swapCodeField}>
                {usingRecoveryCode ? "Use a code from your authenticator instead" : "Use a recovery code instead"}
              </button>
              <button
                type="button"
                className="text-sm text-[#2563EB] hover:underline"
                onClick={() => {
                  setCodeNeeded(false);
                  setUsingRecoveryCode(false);
                  setRememberBrowser(false);
                  setCode("");
                  submit.reset();
                }}
              >
                Back
              </button>
            </div>
          </>
        ) : (
          <>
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
          </>
        )}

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
