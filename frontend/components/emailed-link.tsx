"use client";

import { Suspense, useCallback, useState, type FormEvent, type ReactNode } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { isApiError } from "@/lib/api";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { usePasswordRefusal } from "@/components/ui/use-password-refusal";

/**
 * Wraps a page opened from an emailed link, <public address>/<page>?token=<token>.
 * Inside it, `useLinkToken` reads the token.
 */
export function EmailedLinkPage({ children }: { children: ReactNode }) {
  // useSearchParams needs a Suspense boundary.
  return <Suspense fallback={null}>{children}</Suspense>;
}

/**
 * The token of the emailed link the page was opened from. `notValid` is true
 * when the link has no token or the API answered that it cannot be used: one
 * state for every reason, the page never learns which it was.
 * `isNotValid(err)` notes that answer, and is false for any other error.
 */
export function useLinkToken() {
  const token = useSearchParams().get("token") ?? "";
  const [notValid, setNotValid] = useState(!token);
  const isNotValid = useCallback((err: unknown) => {
    if (!isApiError(err, "gone")) return false;
    setNotValid(true);
    return true;
  }, []);
  return { token, notValid, isNotValid };
}

/**
 * What the pages that set a password from an emailed link share: the form
 * that uses the link.
 *
 * `use(token)` checks the fields and makes the API call; what it throws is
 * shown through `submit.error` (`fallback` when it carries no text). On
 * success the person lands on `landsOn`: the dashboard, for a link that
 * opens a session. `notValid` is that of
 * `useLinkToken`. `refused` is for `PasswordRequirements`, while `password`
 * is still the one the API refused.
 */
export function useEmailedLink({
  use,
  password,
  fallback,
  landsOn = "/dashboard",
}: {
  use: (token: string) => Promise<void>;
  password: string;
  fallback: string;
  landsOn?: string;
}) {
  const router = useRouter();
  const { token, notValid, isNotValid } = useLinkToken();
  const refusal = usePasswordRefusal();

  const submit = useAsyncAction(
    async () => {
      try {
        await use(token);
      } catch (err) {
        if (isNotValid(err)) return;
        refusal.note(err, password);
        throw err;
      }
      router.replace(landsOn);
    },
    { fallback }
  );

  return {
    notValid,
    submit,
    refused: refusal.requirementFor(password),
    onSubmit(e: FormEvent) {
      e.preventDefault();
      void submit.run();
    },
  };
}
