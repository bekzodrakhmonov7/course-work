"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { EmailedLinkPage } from "@/components/emailed-link";
import { SignedOutCard } from "@/components/signed-out-card";
import { ErrorBanner } from "@/components/ui/error-banner";
import { describeError, isApiError } from "@/lib/api";

/**
 * Where an unlock link leads: <public address>/unlock?token=<token>.
 * It uses the link at once and sends the person to the sign-in page. Like the
 * other pages opened from an emailed link it is outside the session gate;
 * unlike them it opens no session and leaves an existing one alone.
 */
export default function UnlockPage() {
  return (
    <EmailedLinkPage>
      <Unlock />
    </EmailedLinkPage>
  );
}

function Unlock() {
  const router = useRouter();
  const { unlock } = useAuth();
  const token = useSearchParams().get("token") ?? "";
  // One state for every reason the link cannot be used: the page never learns which it was.
  const [notValid, setNotValid] = useState(!token);
  const [error, setError] = useState("");
  // The link works once, and in development React runs an effect twice.
  const used = useRef(false);

  useEffect(() => {
    if (!token || used.current) return;
    used.current = true;
    unlock(token).then(
      () => router.replace("/login?unlocked=1"),
      (err) => {
        if (isApiError(err, "gone")) setNotValid(true);
        else setError(describeError(err, "The link could not be used"));
      }
    );
  }, [token, unlock, router]);

  if (!notValid && !error) return null;

  return (
    <SignedOutCard title={notValid ? "Link no longer valid" : "Sign in again"}>
      {notValid ? (
        <p role="alert" className="w-full text-center text-sm text-[#0F172A]">
          This link is no longer valid.
        </p>
      ) : (
        <div role="alert" className="w-full">
          <ErrorBanner message={error} />
        </div>
      )}
      <footer className="mt-6 text-center">
        <Link href="/login" className="text-sm text-[#2563EB] font-bold hover:underline">
          Back to sign in
        </Link>
      </footer>
    </SignedOutCard>
  );
}
