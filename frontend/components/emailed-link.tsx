"use client";

import { Suspense, useState, type FormEvent, type ReactNode } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { isApiError } from "@/lib/api";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { usePasswordRefusal } from "@/components/ui/use-password-refusal";

/**
 * Wraps a page opened from an emailed link, <public address>/<page>?token=<token>.
 * Inside it, `useEmailedLink` reads the token.
 */
export function EmailedLinkPage({ children }: { children: ReactNode }) {
  // useSearchParams needs a Suspense boundary.
  return <Suspense fallback={null}>{children}</Suspense>;
}

/**
 * What the pages opened from an emailed link share: the form that uses the
 * link to set a password and so opens a session.
 *
 * `use(token)` checks the fields and makes the API call; what it throws is
 * shown through `submit.error` (`fallback` when it carries no text). On
 * success the person lands on the dashboard. `notValid` is true when the
 * link has no token or the API answered that it cannot be used: one state for
 * every reason, the page never learns which it was. `refused` is for
 * `PasswordRequirements`, while `password` is still the one the API refused.
 */
export function useEmailedLink({
  use,
  password,
  fallback,
}: {
  use: (token: string) => Promise<void>;
  password: string;
  fallback: string;
}) {
  const router = useRouter();
  const token = useSearchParams().get("token") ?? "";
  const [notValid, setNotValid] = useState(!token);
  const refusal = usePasswordRefusal();

  const submit = useAsyncAction(
    async () => {
      try {
        await use(token);
      } catch (err) {
        if (isApiError(err, "gone")) {
          setNotValid(true);
          return;
        }
        refusal.note(err, password);
        throw err;
      }
      router.replace("/dashboard");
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
