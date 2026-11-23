"use client";

import { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { FirstCode, RecoveryCodes } from "@/components/authenticator-modal";
import { useApiClient } from "@/components/shell/use-api-client";
import { SignedOutCard } from "@/components/signed-out-card";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { useAsyncAction } from "@/components/ui/use-async-action";
import type { AuthenticatorSetUp } from "@/lib/api";

/**
 * What the shell shows to a set-up session, in place of the wiki: two-step sign-in is required
 * of everyone and the user has no authenticator. The password is not asked, the session was just
 * opened with it. The wiki opens once the recovery codes are saved, or on a reload after the first code.
 */
export function AuthenticatorSetUpDue() {
  const api = useApiClient();
  const { refreshUser, signOut } = useAuth();
  const [setUp, setSetUp] = useState<AuthenticatorSetUp | null>(null);
  // Set-up is done: the recovery codes to show. The server already gave the browser the cookie of the ordinary
  // session, so that a reload opens the wiki; this page gives way to it once the codes are saved.
  const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null);

  const begin = useAsyncAction(
    async () => setSetUp(await api.auth.beginAuthenticatorSetUp()),
    {
      fallback: "Set-up could not begin",
    },
  );

  return (
    <SignedOutCard
      title="Set up two-step sign-in"
      subtitle="This wiki requires it of every user"
    >
      <div className="w-full space-y-4">
        {recoveryCodes !== null ? (
          // If loading the user fails the codes stay, and "Done" tries again.
          <RecoveryCodes
            codes={recoveryCodes}
            onSaved={() => void refreshUser().catch(() => {})}
          />
        ) : (
          <>
            {setUp === null ? (
              <>
                <p className="text-sm text-foreground">
                  From now on, signing in asks for a code from an authenticator
                  app on your own device after your password. Set one up to go
                  on.
                </p>
                <ErrorBanner message={begin.error} />
                <Button
                  type="button"
                  className="w-full"
                  disabled={begin.pending}
                  onClick={() => void begin.run()}
                >
                  Set up an authenticator
                </Button>
              </>
            ) : (
              <FirstCode
                setUp={setUp}
                complete={async (code) => {
                  const completed =
                    await api.auth.completeAuthenticatorSetUp(code);
                  setRecoveryCodes(completed.recoveryCodes);
                }}
              />
            )}
            <Button
              type="button"
              variant="secondary"
              className="w-full"
              onClick={() =>
                signOut().catch(() =>
                  window.alert(
                    "Could not sign out. Check the connection and try again.",
                  ),
                )
              }
            >
              Sign out
            </Button>
          </>
        )}
      </div>
    </SignedOutCard>
  );
}
