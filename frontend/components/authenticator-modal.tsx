"use client";

import { useState, type FormEvent } from "react";
import { QRCodeSVG } from "qrcode.react";
import { useAuth } from "@/components/auth-provider";
import { useApiClient } from "@/components/shell/use-api-client";
import { Button } from "@/components/ui/button";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { useAsyncAction } from "@/components/ui/use-async-action";
import type { AuthenticatorSetUp } from "@/lib/api";

/**
 * Two-step sign-in in account settings: whether the signed-in user has an
 * authenticator, and setting one up. Mount only while open.
 */
export function AuthenticatorModal({ onClose }: { onClose: () => void }) {
  const { user } = useAuth();
  // Set up in this dialog a moment ago; the user as loaded may not say so yet.
  const [justSetUp, setJustSetUp] = useState(false);

  return (
    <Modal title="Two-step sign-in" isOpen onClose={onClose}>
      <div className="space-y-4">
        {user?.has_authenticator || justSetUp ? (
          <p role="status" className="text-sm text-foreground">
            An authenticator is set up. Signing in asks for a code from it after your password.
          </p>
        ) : (
          <>
            <p className="text-sm text-foreground">
              No authenticator is set up. Signing in asks for your password only.
            </p>
            <SetUp onDone={() => setJustSetUp(true)} />
          </>
        )}
        <Button type="button" variant="secondary" className="w-full" onClick={onClose}>
          Close
        </Button>
      </div>
    </Modal>
  );
}

/** Setting up an authenticator: the password, then the QR code and the secret, then a first code. */
function SetUp({ onDone }: { onDone: () => void }) {
  const api = useApiClient();
  const { refreshUser } = useAuth();
  const [password, setPassword] = useState("");
  const [setUp, setSetUp] = useState<AuthenticatorSetUp | null>(null);
  const [code, setCode] = useState("");

  const begin = useAsyncAction(async () => setSetUp(await api.auth.beginAuthenticatorSetUp(password)), {
    fallback: "Set-up could not begin",
  });
  const confirm = useAsyncAction(
    async () => {
      await api.auth.completeAuthenticatorSetUp(code);
      onDone();
      // Nothing is lost if this fails: the next load of the user says the same.
      await refreshUser().catch(() => {});
    },
    { fallback: "The code could not be confirmed" }
  );

  function submit(e: FormEvent, action: { run: () => Promise<boolean> }) {
    e.preventDefault();
    void action.run();
  }

  if (setUp === null) {
    return (
      <form onSubmit={(e) => submit(e, begin)} noValidate className="space-y-4">
        <ErrorBanner message={begin.error} />
        <Input
          label="Current password"
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          autoComplete="current-password"
          autoFocus
        />
        <Button type="submit" className="w-full" disabled={!password || begin.pending}>
          Set up an authenticator
        </Button>
      </form>
    );
  }

  return (
    <form onSubmit={(e) => submit(e, confirm)} noValidate className="space-y-4">
      <p className="text-sm text-foreground">
        Scan this QR code with your authenticator app, or type the secret into it. Then enter the code the app shows.
      </p>
      <div className="flex justify-center">
        <QRCodeSVG value={setUp.otpauth_uri} size={176} marginSize={2} title="QR code for your authenticator app" />
      </div>
      <p className="break-all text-center font-mono text-sm text-foreground">{setUp.secret}</p>
      <ErrorBanner message={confirm.error} />
      <Input
        label="Code"
        inputMode="numeric"
        value={code}
        onChange={(e) => setCode(e.target.value)}
        autoComplete="one-time-code"
        autoFocus
      />
      <Button type="submit" className="w-full" disabled={!code.trim() || confirm.pending}>
        Confirm
      </Button>
    </form>
  );
}
