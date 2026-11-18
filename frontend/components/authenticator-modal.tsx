"use client";

import { useState, type FormEvent } from "react";
import { QRCodeSVG } from "qrcode.react";
import { useAuth } from "@/components/auth-provider";
import { useApiClient } from "@/components/shell/use-api-client";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Input } from "@/components/ui/input";
import { Modal } from "@/components/ui/modal";
import { useAsyncAction } from "@/components/ui/use-async-action";
import type { AuthenticatorSetUp } from "@/lib/api";

/**
 * Two-step sign-in in account settings: whether the signed-in user has an
 * authenticator, setting one up, and a new set of recovery codes. Mount only while open.
 */
export function AuthenticatorModal({ onClose }: { onClose: () => void }) {
  const { user } = useAuth();
  // Set up in this dialog a moment ago; the user as loaded may not say so yet.
  const [justSetUp, setJustSetUp] = useState(false);
  // A set of recovery codes just received. It is shown this once, so the dialog stays until the user has saved it.
  const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null);
  const [renewing, setRenewing] = useState(false);

  if (recoveryCodes !== null) {
    return (
      <Modal title="Two-step sign-in" isOpen onClose={() => {}}>
        <RecoveryCodes codes={recoveryCodes} onSaved={() => setRecoveryCodes(null)} />
      </Modal>
    );
  }

  return (
    <Modal title="Two-step sign-in" isOpen onClose={onClose}>
      <div className="space-y-4">
        {user?.has_authenticator || justSetUp ? (
          <>
            <p role="status" className="text-sm text-foreground">
              An authenticator is set up. Signing in asks for a code from it after your password.
            </p>
            {renewing ? (
              <NewRecoveryCodes
                onDone={(codes) => {
                  setRenewing(false);
                  setRecoveryCodes(codes);
                }}
              />
            ) : (
              <Button type="button" variant="secondary" className="w-full" onClick={() => setRenewing(true)}>
                New recovery codes
              </Button>
            )}
          </>
        ) : (
          <>
            <p className="text-sm text-foreground">
              No authenticator is set up. Signing in asks for your password only.
            </p>
            <SetUp
              onDone={(codes) => {
                setJustSetUp(true);
                setRecoveryCodes(codes);
              }}
            />
          </>
        )}
        <Button type="button" variant="secondary" className="w-full" onClick={onClose}>
          Close
        </Button>
      </div>
    </Modal>
  );
}

function submit(e: FormEvent, action: { run: () => Promise<boolean> }) {
  e.preventDefault();
  void action.run();
}

/** Setting up an authenticator: the password, then the QR code and the secret, then a first code. */
function SetUp({ onDone }: { onDone: (recoveryCodes: string[]) => void }) {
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
      onDone(await api.auth.completeAuthenticatorSetUp(code));
      // Nothing is lost if this fails: the next load of the user says the same.
      await refreshUser().catch(() => {});
    },
    { fallback: "The code could not be confirmed" }
  );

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

/** Asking for a new set of recovery codes: the password and a code from the authenticator. */
function NewRecoveryCodes({ onDone }: { onDone: (recoveryCodes: string[]) => void }) {
  const api = useApiClient();
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");

  const ask = useAsyncAction(async () => onDone(await api.auth.newRecoveryCodes(password, code)), {
    fallback: "New recovery codes could not be given",
  });

  return (
    <form onSubmit={(e) => submit(e, ask)} noValidate className="space-y-4">
      <p className="text-sm text-foreground">The recovery codes you have now stop working once you get new ones.</p>
      <ErrorBanner message={ask.error} />
      <Input
        label="Current password"
        type="password"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        autoComplete="current-password"
        autoFocus
      />
      <Input
        label="Code"
        inputMode="numeric"
        value={code}
        onChange={(e) => setCode(e.target.value)}
        autoComplete="one-time-code"
      />
      <Button type="submit" className="w-full" disabled={!password || !code.trim() || ask.pending}>
        Get new recovery codes
      </Button>
    </form>
  );
}

/** A set of recovery codes, shown once: nothing leads on until the user says they have saved it. */
function RecoveryCodes({ codes, onSaved }: { codes: string[]; onSaved: () => void }) {
  const [saved, setSaved] = useState(false);
  const [copied, setCopied] = useState(false);
  const asText = codes.join("\n");

  return (
    <div className="space-y-4">
      <p className="text-sm text-foreground">
        These are your recovery codes. If you cannot use your authenticator, each of them signs you in once in its
        place. Keep them somewhere safe: they are not shown again.
      </p>
      <ul aria-label="Recovery codes" className="grid grid-cols-2 gap-1 text-center font-mono text-sm text-foreground">
        {codes.map((code) => (
          <li key={code}>{code}</li>
        ))}
      </ul>
      <div className="flex justify-center gap-4 text-sm">
        <button
          type="button"
          className="text-primary hover:underline"
          onClick={() => {
            // A browser that refuses leaves the codes on the screen to copy by hand.
            void navigator.clipboard.writeText(asText).then(
              () => setCopied(true),
              () => {}
            );
          }}
        >
          {copied ? "Copied" : "Copy"}
        </button>
        <a
          className="text-primary hover:underline"
          download="recovery-codes.txt"
          href={`data:text/plain;charset=utf-8,${encodeURIComponent(`${asText}\n`)}`}
        >
          Download
        </a>
      </div>
      <Checkbox label="I have saved these codes" checked={saved} onChange={(e) => setSaved(e.target.checked)} />
      <Button type="button" className="w-full" disabled={!saved} onClick={onSaved}>
        Done
      </Button>
    </div>
  );
}
