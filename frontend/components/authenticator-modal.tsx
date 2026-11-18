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
 * authenticator, setting one up, moving it to another device, turning it off,
 * a new set of recovery codes, and forgetting all remembered browsers. Mount only while open.
 */
export function AuthenticatorModal({ onClose }: { onClose: () => void }) {
  const api = useApiClient();
  const { user, refreshUser } = useAuth();
  // Set up or turned off in this dialog a moment ago; the user as loaded may not say so yet.
  const [changedTo, setChangedTo] = useState<boolean | null>(null);
  // A set of recovery codes just received. It is shown this once, so the dialog stays until the user has saved it.
  const [recoveryCodes, setRecoveryCodes] = useState<string[] | null>(null);
  // What the user chose to do with the authenticator they have.
  const [action, setAction] = useState<"new-recovery-codes" | "move" | "turn-off" | null>(null);
  const forgetBrowsers = useAsyncAction(() => api.auth.forgetRememberedBrowsers(), {
    fallback: "The browsers could not be forgotten",
  });
  const [browsersForgotten, setBrowsersForgotten] = useState(false);
  const showCodes = (codes: string[]) => {
    setAction(null);
    setRecoveryCodes(codes);
  };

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
        {(changedTo ?? user?.has_authenticator) ? (
          <>
            <p role="status" className="text-sm text-foreground">
              An authenticator is set up. Signing in asks for a code from it after your password.
            </p>
            {action === "new-recovery-codes" && (
              <PasswordAndCode
                note="The recovery codes you have now stop working once you get new ones."
                submitLabel="Get new recovery codes"
                fallback="New recovery codes could not be given"
                onSubmit={async (password, code) => showCodes(await api.auth.newRecoveryCodes({ password, code }))}
              />
            )}
            {action === "move" && <Move onDone={showCodes} />}
            {action === "turn-off" && (
              <PasswordAndCode
                note="Without an authenticator, signing in asks for your password only. Your recovery codes stop working."
                submitLabel="Turn off the authenticator"
                fallback="The authenticator could not be turned off"
                onSubmit={async (password, code) => {
                  await api.auth.turnOffAuthenticator({ password, code });
                  setAction(null);
                  setChangedTo(false);
                  // Nothing is lost if this fails: the next load of the user says the same.
                  await refreshUser().catch(() => {});
                }}
              />
            )}
            {action === null && (
              <>
                <Button type="button" variant="secondary" className="w-full" onClick={() => setAction("move")}>
                  Move to another device
                </Button>
                <Button
                  type="button"
                  variant="secondary"
                  className="w-full"
                  onClick={() => setAction("new-recovery-codes")}
                >
                  New recovery codes
                </Button>
                <ErrorBanner message={forgetBrowsers.error} />
                {browsersForgotten && (
                  <p role="status" className="text-sm text-foreground">
                    Every browser asks for a code at your next sign-in.
                  </p>
                )}
                <Button
                  type="button"
                  variant="secondary"
                  className="w-full"
                  disabled={forgetBrowsers.pending}
                  onClick={() => void forgetBrowsers.run().then(setBrowsersForgotten)}
                >
                  Forget all browsers
                </Button>
                {/* While two-step sign-in is required of everyone, nobody turns their authenticator off. */}
                {!user?.two_step_sign_in_required && (
                  <Button type="button" variant="destructive" className="w-full" onClick={() => setAction("turn-off")}>
                    Turn off
                  </Button>
                )}
              </>
            )}
          </>
        ) : (
          <>
            <p className="text-sm text-foreground">
              No authenticator is set up. Signing in asks for your password only.
            </p>
            <SetUp
              onDone={(codes) => {
                setChangedTo(true);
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

/** What a first code does in an ordinary session: the recovery codes go to `onDone`, and the user is loaded again. */
function useComplete(onDone: (recoveryCodes: string[]) => void) {
  const api = useApiClient();
  const { refreshUser } = useAuth();
  return async (code: string) => {
    onDone((await api.auth.completeAuthenticatorSetUp(code)).recoveryCodes);
    // Nothing is lost if this fails: the next load of the user says the same.
    await refreshUser().catch(() => {});
  };
}

/** Setting up an authenticator: the password, then the QR code and the secret, then a first code. */
function SetUp({ onDone }: { onDone: (recoveryCodes: string[]) => void }) {
  const api = useApiClient();
  const complete = useComplete(onDone);
  const [password, setPassword] = useState("");
  const [setUp, setSetUp] = useState<AuthenticatorSetUp | null>(null);

  const begin = useAsyncAction(async () => setSetUp(await api.auth.beginAuthenticatorSetUp(password)), {
    fallback: "Set-up could not begin",
  });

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

  return <FirstCode setUp={setUp} complete={complete} />;
}

/** Moving the authenticator to another device: the password and a code from the device in use, then set-up again. */
function Move({ onDone }: { onDone: (recoveryCodes: string[]) => void }) {
  const api = useApiClient();
  const complete = useComplete(onDone);
  const [setUp, setSetUp] = useState<AuthenticatorSetUp | null>(null);

  if (setUp === null) {
    return (
      <PasswordAndCode
        note="Enter a code from the authenticator you have now. It keeps working until you have entered a first code from the new one."
        submitLabel="Continue"
        fallback="The move could not begin"
        onSubmit={async (password, code) => setSetUp(await api.auth.beginAuthenticatorMove({ password, code }))}
      />
    );
  }
  return <FirstCode setUp={setUp} complete={complete} />;
}

/**
 * The QR code and the secret for a new device, and the first code from it, which `complete` is given:
 * it makes the device the user's authenticator.
 */
export function FirstCode({ setUp, complete }: { setUp: AuthenticatorSetUp; complete: (code: string) => Promise<void> }) {
  const [code, setCode] = useState("");

  const confirm = useAsyncAction(() => complete(code), { fallback: "The code could not be confirmed" });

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

/** What every action on an authenticator the user has asks first: the password and a code from the authenticator. */
function PasswordAndCode({
  note,
  submitLabel,
  fallback,
  onSubmit,
}: {
  note: string;
  submitLabel: string;
  /** What to say when the refusal says nothing fit to show. */
  fallback: string;
  onSubmit: (password: string, code: string) => Promise<void>;
}) {
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");

  const ask = useAsyncAction(() => onSubmit(password, code), { fallback });

  return (
    <form onSubmit={(e) => submit(e, ask)} noValidate className="space-y-4">
      <p className="text-sm text-foreground">{note}</p>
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
        {submitLabel}
      </Button>
    </form>
  );
}

/** A set of recovery codes, shown once: nothing leads on until the user says they have saved it. */
export function RecoveryCodes({ codes, onSaved }: { codes: string[]; onSaved: () => void }) {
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
