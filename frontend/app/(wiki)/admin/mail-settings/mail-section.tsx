"use client";

import { useEffect, useId, useState } from "react";
import { useAuth } from "@/components/auth-provider";
import {
  LoadedSettings,
  NumberSettingRow,
  SettingRow,
  SettingsForm,
  numberTyped,
} from "@/components/settings-sections";
import { useApiClient } from "@/components/shell/use-api-client";
import { Button } from "@/components/ui/button";
import { Icon } from "@/components/ui/icon";
import { Input } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { useAsyncAction } from "@/components/ui/use-async-action";
import { useResource } from "@/components/ui/use-resource";
import { cn } from "@/lib/utils";
import type { MailSettings, MailSettingsChange, MailTestOutcome } from "@/lib/api";

type TlsMode = MailSettings["tls"];

const TLS_MODES: { value: TlsMode; label: string }[] = [
  { value: "starttls", label: "STARTTLS" },
  { value: "tls", label: "TLS" },
  { value: "none", label: "None" },
];

/** What the TLS mode chosen does, said under "Encryption". */
const TLS_NOTE: Record<TlsMode, string> = {
  starttls: "Upgraded after connecting, usually port 587.",
  tls: "Encrypted from the start, usually port 465.",
  none: "In the clear, not encrypted. An installation refuses it, but for the mail catcher of a demonstration.",
};

/** How mail goes under each TLS mode, in the footer's sentence. */
const TLS_HOW: Record<TlsMode, string> = { starttls: "over STARTTLS", tls: "over TLS", none: "in the clear" };

/** What is to become of the password at the next save: kept as it is, replaced by the one typed, or cleared. */
type PasswordChange = "keep" | "replace" | "clear";

/**
 * The mail server the wiki sends invitations and emailed links through, for system administrators. The password is
 * never shown, only whether it is set. A change holds from the next mail sent; a test mail checks the settings in
 * force, so it waits for a change to be saved. The bounds are the server's: a value outside them is refused with its
 * sentence.
 */
export function MailSection() {
  const settingsRes = useResource((api) => api.mailSettings.get(), [], {
    fallback: "Failed to load the mail settings",
  });

  return <LoadedSettings resource={settingsRes}>{(settings) => <MailForm settings={settings} />}</LoadedSettings>;
}

function MailForm({ settings }: { settings: MailSettings }) {
  const api = useApiClient();
  const [current, setCurrent] = useState(settings);
  const [host, setHost] = useState(settings.host);
  const [port, setPort] = useState(String(settings.port));
  const [tls, setTls] = useState(settings.tls);
  const [username, setUsername] = useState(settings.username ?? "");
  const [passwordChange, setPasswordChange] = useState<PasswordChange>("keep");
  const [password, setPassword] = useState("");
  const [timeoutTyped, setTimeoutTyped] = useState(String(settings.timeout_seconds));
  const [sender, setSender] = useState(settings.sender);
  const [saved, setSaved] = useState(false);

  function show(shown: MailSettings) {
    setHost(shown.host);
    setPort(String(shown.port));
    setTls(shown.tls);
    setUsername(shown.username ?? "");
    setPasswordChange("keep");
    setPassword("");
    setTimeoutTyped(String(shown.timeout_seconds));
    setSender(shown.sender);
  }

  function changePassword(to: PasswordChange) {
    setPasswordChange(to);
    setPassword("");
  }

  const unsaved =
    host !== current.host ||
    port.trim() !== String(current.port) ||
    tls !== current.tls ||
    username !== (current.username ?? "") ||
    timeoutTyped.trim() !== String(current.timeout_seconds) ||
    sender !== current.sender ||
    passwordChange === "clear" ||
    (passwordChange === "replace" && password !== "");

  const save = useAsyncAction(
    async () => {
      // Sent as typed: an empty or a fractional number is the server's to refuse.
      const change: MailSettingsChange = {
        host,
        port: numberTyped(port),
        tls,
        username: username === "" ? null : username,
        timeout_seconds: numberTyped(timeoutTyped),
        sender,
      };
      // Left out, the password stays as it is.
      if (passwordChange === "clear") change.password = null;
      else if (passwordChange === "replace" && password !== "") change.password = password;
      const now = await api.mailSettings.set(change);
      setCurrent(now);
      show(now);
      setSaved(true);
    },
    { fallback: "Failed to save the mail settings" }
  );

  return (
    <SettingsForm
      action={save}
      unsaved={unsaved}
      saved={saved}
      sentence={
        [host, port, sender].some((typed) => typed.trim() === "")
          ? null
          : `Mail goes through ${host}:${port.trim()} ${TLS_HOW[tls]}` +
            `${username.trim() ? `, signed in as ${username}` : ", without signing in"}, from ${sender}.`
      }
      onDiscard={() => {
        show(current);
        setSaved(false);
      }}
    >
      <SettingRow label="Host and port" control="text">
        <div className="min-w-0 flex-1">
          <Input aria-label="Host" value={host} onChange={(e) => setHost(e.target.value)} />
        </div>
        <span aria-hidden className="text-fg-muted">
          :
        </span>
        <div className="w-18 shrink-0">
          <Input
            aria-label="Port"
            inputMode="numeric"
            autoComplete="off"
            value={port}
            onChange={(e) => setPort(e.target.value)}
            className="text-right tabular-nums"
          />
        </div>
      </SettingRow>
      <SettingRow label="Encryption" description={TLS_NOTE[tls]} control="text">
        <Segmented label="TLS mode" options={TLS_MODES} value={tls} onChange={setTls} />
      </SettingRow>
      <TextSettingRow
        label="User name"
        description="Empty for a server that takes mail without signing in."
        value={username}
        onChange={setUsername}
      />
      <SettingRow label="Password" description="Never shown again once saved." control="text">
        <div className="flex min-h-8 min-w-0 flex-1 items-center gap-2">
          {passwordChange === "replace" ? (
            <>
              <div className="min-w-0 flex-1">
                <Input
                  aria-label="New password"
                  placeholder="New password"
                  type="password"
                  autoComplete="new-password"
                  autoFocus
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />
              </div>
              <Button type="button" size="sm" variant="secondary" onClick={() => changePassword("keep")}>
                Cancel
              </Button>
            </>
          ) : passwordChange === "clear" ? (
            <>
              <span className="text-warning">Cleared when you save</span>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                className="ml-auto"
                onClick={() => changePassword("keep")}
              >
                Keep it
              </Button>
            </>
          ) : current.password_set ? (
            <>
              <span aria-hidden className="tracking-[2px] text-fg-muted">
                ••••••••
              </span>
              <span className="rounded-sm bg-success-subtle px-1.5 py-0.5 text-xs font-medium text-success">Set</span>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                className="ml-auto"
                onClick={() => changePassword("replace")}
              >
                Replace
              </Button>
              <Button type="button" size="sm" variant="secondary" onClick={() => changePassword("clear")}>
                Clear
              </Button>
            </>
          ) : (
            <>
              <span className="rounded-sm bg-surface-muted px-1.5 py-0.5 text-xs font-medium text-fg-muted">Not set</span>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                className="ml-auto"
                onClick={() => changePassword("replace")}
              >
                Set a password
              </Button>
            </>
          )}
        </div>
      </SettingRow>
      <TextSettingRow label="Sender address" value={sender} onChange={setSender} />
      <NumberSettingRow label="Timeout" unit="seconds" control="text" value={timeoutTyped} onChange={setTimeoutTyped} />
      <TestMailRow unsaved={unsaved} />
    </SettingsForm>
  );
}

/** A setting that is one line of text. */
function TextSettingRow({
  label,
  description,
  value,
  onChange,
}: {
  label: string;
  description?: string;
  value: string;
  onChange: (typed: string) => void;
}) {
  const id = useId();
  return (
    <SettingRow label={label} htmlFor={id} description={description} descriptionId={`${id}-about`} control="text">
      <div className="min-w-0 flex-1">
        <Input
          id={id}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          aria-describedby={description ? `${id}-about` : undefined}
        />
      </div>
    </SettingRow>
  );
}

/**
 * The test mail, a row of the mail server's card: it goes to the caller's own address with the settings saved, so
 * while the card holds a change it waits for the save, and what an earlier test said is no longer shown.
 */
function TestMailRow({ unsaved }: { unsaved: boolean }) {
  const api = useApiClient();
  const { user } = useAuth();
  const [outcome, setOutcome] = useState<MailTestOutcome | null>(null);

  const send = useAsyncAction(
    async () => {
      setOutcome(null);
      setOutcome(await api.mailSettings.sendTestMail());
    },
    { fallback: "Failed to send the test mail" }
  );

  const { reset } = send;
  useEffect(() => {
    if (!unsaved) return;
    setOutcome(null);
    reset();
  }, [unsaved, reset]);

  const failure = send.error || (outcome && !outcome.sent && `The mail server did not take the test mail: ${outcome.error}`);
  const sent = !unsaved && outcome?.sent;
  return (
    <SettingRow
      label="Test mail"
      control="own"
      description={
        failure && !unsaved ? (
          <p role="alert" className="text-danger">
            {failure}
          </p>
        ) : (
          <p role="status" className={cn("flex items-start gap-1.5", sent && "text-success")}>
            {sent && <Icon name="check" className="mt-0.5 text-[16px]" />}
            {unsaved
              ? "Save first: a test mail uses the settings saved."
              : sent
                ? `A test mail was sent to ${user?.email ?? "your address"}.`
                : "Goes to your own address, with the settings saved."}
          </p>
        )
      }
    >
      <Button type="button" variant="secondary" disabled={unsaved || send.pending} onClick={() => void send.run()}>
        Send test mail
      </Button>
    </SettingRow>
  );
}
