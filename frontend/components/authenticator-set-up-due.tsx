"use client";

import { useState } from "react";
import { useAuth } from "@/components/auth-provider";
import { FirstCode, RecoveryCodes } from "@/components/authenticator-modal";
import { useApiClient } from "@/components/shell/use-api-client";
import { SignedOutCard } from "@/components/signed-out-card";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { useAsyncAction } from "@/components/ui/use-async-action";
import type { AuthenticatorSetUp, SetUpSessionCompleted } from "@/lib/api";

/**
 * What the shell shows to a set-up session, in place of the wiki: two-step sign-in is required
 * of everyone and the user has no authenticator. The password is not asked, the session was just
 * opened with it. The wiki opens once the recovery codes are saved.
 */
export function AuthenticatorSetUpDue() {
  const api = useApiClient();
  const { startSession, signOut } = useAuth();
  const [setUp, setSetUp] = useState<AuthenticatorSetUp | null>(null);
  // Set-up is done and the ordinary session is here; it starts once the recovery codes are saved.
  const [completed, setCompleted] = useState<SetUpSessionCompleted | null>(null);

  const begin = useAsyncAction(async () => setSetUp(await api.auth.beginAuthenticatorSetUp()), {
    fallback: "Set-up could not begin",
  });

  return (
    <SignedOutCard title="Set up two-step sign-in" subtitle="This wiki requires it of every user">
      <div className="w-full space-y-4">
        {completed !== null ? (
          <RecoveryCodes codes={completed.recoveryCodes} onSaved={() => startSession(completed.session)} />
        ) : (
          <>
            {setUp === null ? (
              <>
                <p className="text-sm text-foreground">
                  From now on, signing in asks for a code from an authenticator app on your own device after your
                  password. Set one up to go on.
                </p>
                <ErrorBanner message={begin.error} />
                <Button type="button" className="w-full" disabled={begin.pending} onClick={() => void begin.run()}>
                  Set up an authenticator
                </Button>
              </>
            ) : (
              <FirstCode
                setUp={setUp}
                complete={async (code) => setCompleted(await api.auth.completeSetUpSession(code))}
              />
            )}
            <Button type="button" variant="secondary" className="w-full" onClick={signOut}>
              Sign out
            </Button>
          </>
        )}
      </div>
    </SignedOutCard>
  );
}
